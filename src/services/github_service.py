"""Service d'accès à l'API GitHub et aux dépôts Git locaux.

Ce service prépare les versions BASE et HEAD d'une Pull Request pour les agents
de revue. Il ne lance jamais le code du dépôt analysé.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from config.settings import Settings

from src.language_engine.detector import LanguageDetector

GITHUB_API_URL = "https://api.github.com"
REQUEST_TIMEOUT = 30
SHA_PATTERN = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")
OWNER_REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9_.-]+\Z")
WORKSPACE_PATTERN = re.compile(r"[A-Za-z0-9_-]+\Z")


class GitHubServiceError(RuntimeError):
    """Erreur lors de la communication avec GitHub ou Git local."""


def _retry_after_seconds(value: str | None) -> float | None:
    """Convertit un en-tête Retry-After (secondes ou date HTTP) en délai positif."""
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except (TypeError, ValueError):
        try:
            target = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        return max(0.0, (target - datetime.now(UTC)).total_seconds())


def _rate_limit_reset_seconds(value: str | None) -> float | None:
    """Délai avant réinitialisation du quota GitHub (X-RateLimit-Reset, epoch Unix)."""
    if not value:
        return None
    try:
        return max(0.0, float(value) - time.time())
    except (TypeError, ValueError):
        return None


class GitHubService:
    """Récupère une PR, prépare le dépôt et construit les snapshots BASE/HEAD."""

    def __init__(
        self,
        token: str | None = None,
        timeout: int | None = None,
        detector: LanguageDetector | None = None,
    ) -> None:
        self.settings = Settings()
        self.token = token if token is not None else self.settings.github_token
        if timeout is None:
            timeout = int(getattr(self.settings, "tool_timeout_seconds", REQUEST_TIMEOUT))
        self.timeout = max(1, int(timeout))
        self.github_retry_attempts = max(
            1, int(getattr(self.settings, "github_retry_attempts", 3))
        )
        self.github_retry_backoff_seconds = max(
            0.0, float(getattr(self.settings, "github_retry_backoff_seconds", 1.0))
        )
        self.git_timeout_seconds = max(1, self.settings.git_timeout_seconds)
        self.git_retry_attempts = self.settings.git_retry_attempts
        self.git_retry_backoff_seconds = self.settings.git_retry_backoff_seconds
        self.max_file_size_bytes = max(1, self.settings.max_file_size_kb) * 1024
        self.max_repo_size_bytes = max(1, self.settings.max_repo_size_mb) * 1024 * 1024
        self.detector = detector or LanguageDetector()

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "Code-Review-Multi-Agent",
            }
        )
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"

    @staticmethod
    def parse_pr_url(url: str) -> tuple[str, str, int]:
        """Extrait owner, repository et numéro depuis une URL de PR GitHub."""
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != "github.com"
            or parsed.username
            or parsed.password
        ):
            raise ValueError("URL GitHub invalide.")

        match = re.fullmatch(r"/([^/]+)/([^/]+)/pull/(\d+)/?", parsed.path)
        if not match:
            raise ValueError(
                "L'URL doit être de la forme https://github.com/owner/repository/pull/123"
            )

        owner, repository, number = match.groups()
        return owner, repository, int(number)

    def _get(self, endpoint: str, params: dict | None = None) -> Any:
        """Requête GET avec retries contrôlés ; transforme les erreurs en erreurs métier."""
        url = f"{GITHUB_API_URL}{endpoint}"
        attempts = max(1, int(getattr(self, "github_retry_attempts", 3)))
        backoff = max(0.0, float(getattr(self, "github_retry_backoff_seconds", 1.0)))
        timeout = getattr(self, "timeout", REQUEST_TIMEOUT)

        for attempt in range(attempts):
            last_attempt = attempt + 1 >= attempts
            try:
                response = self.session.get(url, params=params, timeout=timeout)
            except requests.RequestException as exc:
                if not last_attempt:
                    time.sleep(min(backoff * (2**attempt), max(float(timeout), 1.0)))
                    continue
                raise GitHubServiceError(f"Impossible de contacter GitHub : {exc}") from exc

            status = response.status_code
            headers = getattr(response, "headers", {}) or {}

            if status == 401:
                raise GitHubServiceError("Token GitHub invalide ou expiré.")
            if status == 404:
                raise GitHubServiceError("Dépôt ou Pull Request introuvable ou inaccessible.")

            if status == 403:
                remaining = headers.get("X-RateLimit-Remaining")
                if remaining == "0":
                    wait = _rate_limit_reset_seconds(headers.get("X-RateLimit-Reset"))
                    if not last_attempt and wait is not None and wait <= max(float(timeout), 1.0):
                        if wait > 0:
                            time.sleep(wait + 0.05)
                        continue
                    raise GitHubServiceError("Limite de requêtes GitHub atteinte.")
                raise GitHubServiceError("Accès refusé par GitHub.")

            if status == 429 or 500 <= status <= 599:
                wait = _retry_after_seconds(headers.get("Retry-After"))
                if status == 429 and wait is None:
                    wait = _rate_limit_reset_seconds(headers.get("X-RateLimit-Reset"))
                if wait is None:
                    wait = backoff * (2**attempt)
                wait = min(max(wait, 0.0), max(float(timeout), 1.0))
                if not last_attempt:
                    if wait > 0:
                        time.sleep(wait)
                    continue
                if status == 429:
                    raise GitHubServiceError(
                        "Limite de requêtes GitHub atteinte après "
                        f"{attempts} tentative(s) (HTTP 429)."
                    )
                raise GitHubServiceError(
                    f"Erreur API GitHub : HTTP {status} après {attempts} tentative(s)."
                )

            try:
                response.raise_for_status()
                return response.json()
            except requests.HTTPError as exc:
                raise GitHubServiceError(f"Erreur API GitHub : HTTP {status}") from exc
            except ValueError as exc:
                raise GitHubServiceError("GitHub a retourné une réponse JSON invalide.") from exc

        raise GitHubServiceError("Impossible de contacter GitHub après plusieurs tentatives.")

    @staticmethod
    def _validate_repository_coordinates(
        owner: str,
        repository: str,
        number: int | None = None,
    ) -> None:
        if not OWNER_REPOSITORY_PATTERN.fullmatch(owner):
            raise ValueError("Nom du propriétaire GitHub invalide.")
        if not OWNER_REPOSITORY_PATTERN.fullmatch(repository):
            raise ValueError("Nom du dépôt GitHub invalide.")
        if number is not None and number < 1:
            raise ValueError("Le numéro de PR doit être positif.")

    def get_pull_request(
        self,
        owner: str,
        repository: str,
        number: int,
    ) -> dict[str, Any]:
        """Récupère les métadonnées d'une Pull Request."""
        self._validate_repository_coordinates(owner, repository, number)
        data = self._get(f"/repos/{owner}/{repository}/pulls/{number}")

        try:
            return {
                "owner": owner,
                "repository": repository,
                "number": number,
                "title": data["title"],
                "state": data["state"],
                "html_url": data["html_url"],
                "base_sha": data["base"]["sha"],
                "head_sha": data["head"]["sha"],
                "base_branch": data["base"]["ref"],
                "head_branch": data["head"]["ref"],
                "base_repository": data["base"]["repo"]["full_name"]
                if data["base"].get("repo")
                else None,
                "head_repository": data["head"]["repo"]["full_name"]
                if data["head"].get("repo")
                else None,
            }
        except (KeyError, TypeError) as exc:
            raise GitHubServiceError(
                "Les métadonnées retournées par GitHub sont incomplètes."
            ) from exc

    def get_changed_files(
        self,
        owner: str,
        repository: str,
        number: int,
    ) -> list[dict[str, Any]]:
        """Récupère tous les fichiers modifiés par la PR, avec pagination."""
        self._validate_repository_coordinates(owner, repository, number)
        files: list[dict[str, Any]] = []
        page = 1

        while True:
            batch = self._get(
                f"/repos/{owner}/{repository}/pulls/{number}/files",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(batch, list):
                raise GitHubServiceError("Format inattendu pour la liste des fichiers.")
            files.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        return files

    @staticmethod
    def normalize_changed_files(files: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Normalise les statuts GitHub et conserve les chemins des renommages."""
        normalized: list[dict[str, Any]] = []
        allowed_statuses = {"added", "modified", "removed", "renamed", "copied"}

        for item in files:
            filename = item.get("filename")
            if not isinstance(filename, str) or not filename:
                continue

            status = item.get("status", "modified")
            if status not in allowed_statuses:
                status = "modified"

            entry: dict[str, Any] = {
                "filename": filename,
                "status": status,
                "previous_filename": item.get("previous_filename"),
                "additions": item.get("additions", 0),
                "deletions": item.get("deletions", 0),
                "changes": item.get("changes", 0),
            }
            if "patch" in item:
                entry["patch"] = item.get("patch")
            normalized.append(entry)

        return normalized

    @staticmethod
    def _is_transient_git_error(message: str) -> bool:
        """Reconnaît les erreurs réseau temporaires."""
        markers = (
            "connection reset", "connection timed out", "connection refused",
            "remote end hung up", "early eof", "unexpected disconnect",
            "could not resolve host", "failed to connect",
            "network is unreachable", "temporary failure in name resolution",
            "curl 18", "curl 28", "curl 35", "curl 56",
            "http 429", "http 500", "http 502", "http 503", "http 504",
            "server returned 5",
        )
        lowered = message.lower()
        return any(marker in lowered for marker in markers)

    def _run_git_process(self, command: list[str], *, text: bool = True):
        """Exécute Git avec retries sur les incidents temporaires."""
        for attempt in range(self.git_retry_attempts):
            try:
                return subprocess.run(
                    command,
                    capture_output=True,
                    text=text,
                    encoding="utf-8" if text else None,
                    errors="replace" if text else None,
                    timeout=self.git_timeout_seconds,
                    check=True,
                )
            except subprocess.TimeoutExpired as exc:
                if attempt + 1 >= self.git_retry_attempts:
                    raise GitHubServiceError(
                        f"Commande Git expirée après {self.git_retry_attempts} tentative(s) "
                        f"(timeout : {self.git_timeout_seconds}s)."
                    ) from exc
                time.sleep(self.git_retry_backoff_seconds * (2 ** attempt))
            except subprocess.CalledProcessError as exc:
                stderr = exc.stderr or (b"" if not text else "")
                error = (
                    stderr.decode("utf-8", errors="replace").strip()
                    if isinstance(stderr, bytes)
                    else str(stderr).strip()
                )
                if (
                    attempt + 1 < self.git_retry_attempts
                    and self._is_transient_git_error(error)
                ):
                    time.sleep(self.git_retry_backoff_seconds * (2 ** attempt))
                    continue
                raise GitHubServiceError(
                    f"Échec de la commande Git : {error or 'Erreur Git inconnue.'}"
                ) from exc
            except FileNotFoundError as exc:
                raise GitHubServiceError(
                    "Git n'est pas installé ou n'est pas accessible dans le PATH."
                ) from exc

        raise GitHubServiceError("La commande Git a échoué après plusieurs tentatives.")

    def _run_git_bytes(self, repository_path: Path, *args: str) -> bytes:
        """Exécute Git et retourne stdout en bytes."""
        command = ["git", "-C", str(repository_path), *args]
        return self._run_git_process(command, text=False).stdout
    def _run_git(self, repository_path: Path, *args: str) -> str:
        """Exécute Git et retourne stdout décodé en UTF-8."""
        output = self._run_git_bytes(repository_path, *args)
        return output.decode("utf-8", errors="replace").strip()

    def _repository_clone_url(self, owner: str, repository: str) -> str:
        """Construit l'URL distante du dépôt GitHub."""
        return f"https://github.com/{owner}/{repository}.git"

    def _prepare_repository_cache(
        self,
        owner: str,
        repository: str,
        number: int,
        base_sha: str,
        head_sha: str,
        base_branch: str | None = None,
    ) -> Path:
        """Prépare un cache bare vérifié et conserve les commits de la PR."""
        self._validate_repository_coordinates(owner, repository, number)
        if not SHA_PATTERN.fullmatch(base_sha) or not SHA_PATTERN.fullmatch(head_sha):
            raise ValueError("SHA BASE ou HEAD invalide.")

        root = Path(self.settings.workspace_dir).resolve()
        cache_root = root / ".repository_cache"
        cache_root.mkdir(parents=True, exist_ok=True)

        cache_path = cache_root / f"{owner}__{repository}.git"
        clone_url = self._repository_clone_url(owner, repository)

        if not cache_path.exists():
            self._run_git_process(["git", "init", "--bare", str(cache_path)])
            self._run_git_process([
                "git", "-C", str(cache_path), "remote", "add", "origin", clone_url
            ])
        else:
            # Ne jamais réinitialiser ni supprimer un cache existant inconnu.
            is_bare = self._run_git_process([
                "git", "-C", str(cache_path), "rev-parse", "--is-bare-repository"
            ]).stdout.strip()
            if is_bare != "true":
                raise GitHubServiceError(
                    f"Cache existant invalide, conservé pour inspection : {cache_path}"
                )

            try:
                cached_url = self._run_git_process([
                    "git", "-C", str(cache_path), "remote", "get-url", "origin"
                ]).stdout.strip()
            except GitHubServiceError as exc:
                raise GitHubServiceError(
                    f"Cache sans remote origin, conservé : {cache_path}"
                ) from exc

            if cached_url.rstrip("/") != clone_url.rstrip("/"):
                raise GitHubServiceError(
                    f"Le cache pointe vers un autre dépôt : {cached_url}. "
                    "Cache conservé."
                )

        # Récupération BASE, avec fallback sur la branche de base.
        try:
            self._run_git_process([
                "git", "-C", str(cache_path), "fetch", "--no-tags", "origin", base_sha
            ])
        except GitHubServiceError:
            if not base_branch:
                raise
            self._run_git_process([
                "git", "-C", str(cache_path), "fetch", "--no-tags",
                "origin", f"refs/heads/{base_branch}",
            ])

        resolved_base = self._run_git_process([
            "git", "-C", str(cache_path), "rev-parse",
            "--verify", f"{base_sha}^{{commit}}",
        ]).stdout.strip()

        if resolved_base.lower() != base_sha.lower():
            raise GitHubServiceError("Le SHA BASE du cache ne correspond pas au SHA demandé.")

        self._run_git_process([
            "git", "-C", str(cache_path), "update-ref",
            f"refs/heads/cache-base-{base_sha}", resolved_base,
        ])

        # Récupération HEAD depuis la référence officielle de la PR.
        try:
            self._run_git_process([
                "git", "-C", str(cache_path), "fetch", "--no-tags",
                "origin", f"refs/pull/{number}/head",
            ])
        except GitHubServiceError:
            self._run_git_process([
                "git", "-C", str(cache_path), "fetch", "--no-tags", "origin", head_sha
            ])

        resolved_head = self._run_git_process([
            "git", "-C", str(cache_path), "rev-parse",
            "--verify", f"{head_sha}^{{commit}}",
        ]).stdout.strip()

        if resolved_head.lower() != head_sha.lower():
            raise GitHubServiceError("Le SHA HEAD du cache ne correspond pas au SHA demandé.")

        self._run_git_process([
            "git", "-C", str(cache_path), "update-ref",
            f"refs/heads/cache-pr-{number}-{head_sha}", resolved_head,
        ])

        return cache_path

    def _clone_from_repository_cache(
        self,
        cache_path: Path,
        owner: str,
        repository: str,
        base_sha: str,
        workspace_name: str | None = None,
    ) -> Path:
        """Crée un workspace indépendant depuis le cache local."""
        if workspace_name is not None and not WORKSPACE_PATTERN.fullmatch(workspace_name):
            raise ValueError("Nom de l'espace de travail invalide.")

        root = Path(self.settings.workspace_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        name = workspace_name or uuid.uuid4().hex
        target = (root / name).resolve()

        if target.parent != root:
            raise GitHubServiceError("Chemin d'espace de travail non autorisé.")
        if target.exists():
            raise GitHubServiceError(f"L'espace de travail existe déjà : {target}")

        try:
            self._run_git_process([
                "git", "clone", "--no-checkout", "--", str(cache_path), str(target)
            ])
            self._run_git_process([
                "git", "-C", str(target), "checkout", "--detach", base_sha
            ])
            self._run_git_process([
                "git", "-C", str(target), "remote", "set-url", "origin",
                self._repository_clone_url(owner, repository),
            ])
        except Exception:
            # Seul le workspace créé par cette opération est nettoyé.
            shutil.rmtree(target, ignore_errors=True)
            raise

        return target

    def clone_repository(
        self,
        owner: str,
        repository: str,
        workspace_name: str | None = None,
    ) -> Path:
        """Clone un dépôt GitHub dans un espace de travail indépendant."""
        self._validate_repository_coordinates(owner, repository)

        if workspace_name is not None and not WORKSPACE_PATTERN.fullmatch(workspace_name):
            raise ValueError("Nom de l'espace de travail invalide.")

        workspace_root = Path(self.settings.workspace_dir).resolve()
        workspace_root.mkdir(parents=True, exist_ok=True)

        analysis_id = workspace_name or uuid.uuid4().hex
        repository_path = (workspace_root / analysis_id).resolve()

        if repository_path.parent != workspace_root:
            raise GitHubServiceError("Chemin d'espace de travail non autorisé.")
        if repository_path.exists():
            raise GitHubServiceError(f"L'espace de travail existe déjà : {repository_path}")

        clone_url = f"https://github.com/{owner}/{repository}.git"
        try:
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--no-checkout",
                    "--",
                    clone_url,
                    str(repository_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.git_timeout_seconds,
                check=True,
            )
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(repository_path, ignore_errors=True)
            raise GitHubServiceError(
                f"Le clonage a dépassé le délai autorisé : {self.git_timeout_seconds}s."
            ) from exc
        except subprocess.CalledProcessError as exc:
            shutil.rmtree(repository_path, ignore_errors=True)
            error = exc.stderr.strip() if exc.stderr else "Erreur Git inconnue."
            raise GitHubServiceError(f"Échec du clonage du dépôt : {error}") from exc
        except FileNotFoundError as exc:
            shutil.rmtree(repository_path, ignore_errors=True)
            raise GitHubServiceError(
                "Git n'est pas installé ou n'est pas accessible dans le PATH."
            ) from exc

        return repository_path

    def fetch_pull_request_commits(
        self,
        repository_path: Path,
        number: int,
        base_sha: str,
        head_sha: str,
        base_branch: str | None = None,
    ) -> dict[str, str]:
        """Vérifie les commits BASE/HEAD et ne télécharge que ceux qui manquent."""
        if number < 1:
            raise ValueError("Le numéro de PR doit être positif.")
        if not SHA_PATTERN.fullmatch(base_sha):
            raise ValueError("SHA BASE invalide.")
        if not SHA_PATTERN.fullmatch(head_sha):
            raise ValueError("SHA HEAD invalide.")

        repository_path = Path(repository_path).resolve()
        if not (repository_path / ".git").exists():
            raise GitHubServiceError(f"Le chemin ne contient pas un dépôt Git : {repository_path}")

        try:
            self._run_git(repository_path, "cat-file", "-e", f"{base_sha}^{{commit}}")
        except GitHubServiceError:
            try:
                self._run_git(repository_path, "fetch", "--no-tags", "origin", base_sha)
            except GitHubServiceError:
                if not base_branch:
                    raise
                self._run_git(
                    repository_path, "fetch", "--no-tags", "origin",
                    f"refs/heads/{base_branch}",
                )

        resolved_base = self._run_git(
            repository_path, "rev-parse", "--verify", f"{base_sha}^{{commit}}"
        )
        if resolved_base.lower() != base_sha.lower():
            raise GitHubServiceError("Le commit BASE récupéré ne correspond pas au SHA demandé.")

        try:
            self._run_git(repository_path, "cat-file", "-e", f"{head_sha}^{{commit}}")
        except GitHubServiceError:
            try:
                self._run_git(
                    repository_path, "fetch", "--no-tags", "origin",
                    f"refs/pull/{number}/head",
                )
            except GitHubServiceError:
                self._run_git(repository_path, "fetch", "--no-tags", "origin", head_sha)

        resolved_head = self._run_git(
            repository_path, "rev-parse", "--verify", f"{head_sha}^{{commit}}"
        )
        if resolved_head.lower() != head_sha.lower():
            raise GitHubServiceError("Le commit HEAD récupéré ne correspond pas au SHA demandé.")

        return {"base_sha": resolved_base, "head_sha": resolved_head}
    def get_commit_files(
        self,
        repository_path: Path,
        commit_sha: str,
    ) -> list[str]:
        """Retourne les chemins des fichiers suivis dans un commit."""
        if not SHA_PATTERN.fullmatch(commit_sha):
            raise ValueError("SHA de commit invalide.")

        output = self._run_git_bytes(
            Path(repository_path),
            "ls-tree",
            "-r",
            "--full-tree",
            "-z",
            "--name-only",
            commit_sha,
        )
        paths: list[str] = []
        for raw_path in output.split(b"\0"):
            if raw_path:
                paths.append(raw_path.decode("utf-8", errors="replace"))
        return paths

    def get_file_size(
        self,
        repository_path: Path,
        commit_sha: str,
        file_path: str,
    ) -> int:
        """Retourne la taille du blob Git sans charger son contenu."""
        if not file_path or file_path.startswith("-"):
            raise ValueError("Chemin de fichier invalide.")
        result = self._run_git(
            Path(repository_path),
            "cat-file",
            "-s",
            f"{commit_sha}:{file_path}",
        )
        try:
            return int(result)
        except ValueError as exc:
            raise GitHubServiceError(f"Taille Git invalide pour le fichier : {file_path}") from exc

    def get_file_content(
        self,
        repository_path: Path,
        commit_sha: str,
        file_path: str,
        *,
        max_size_bytes: int | None = None,
    ) -> str:
        """Extrait un fichier à un commit précis, sans checkout."""
        if not file_path or file_path.startswith("-"):
            raise ValueError("Chemin de fichier invalide.")
        limit = max_size_bytes or self.max_file_size_bytes
        size = self.get_file_size(repository_path, commit_sha, file_path)
        if size > limit:
            raise GitHubServiceError(
                f"Fichier trop volumineux ({size} octets, limite {limit}) : {file_path}"
            )

        content = self._run_git_bytes(
            Path(repository_path),
            "cat-file",
            "blob",
            f"{commit_sha}:{file_path}",
        )
        if len(content) > limit:
            raise GitHubServiceError(f"Fichier trop volumineux après extraction : {file_path}")
        if b"\0" in content:
            raise GitHubServiceError(f"Fichier binaire ignoré : {file_path}")
        return content.decode("utf-8", errors="replace")

    @staticmethod
    def _flatten_language_mapping(files_by_language: Any) -> set[str]:
        """Aplatit le mapping langage -> fichiers retourné par LanguageDetector."""
        paths: set[str] = set()
        if not isinstance(files_by_language, dict):
            return paths
        for values in files_by_language.values():
            if isinstance(values, str):
                paths.add(values)
            elif isinstance(values, (list, tuple, set)):
                paths.update(value for value in values if isinstance(value, str))
        return paths

    def _detect_source_paths(self, file_paths: list[str]) -> dict[str, Any]:
        """Détecte les langages et sélectionne les fichiers analysables."""
        detection = self.detector.detect(file_paths)
        supported = self._flatten_language_mapping(getattr(detection, "files_by_language", {}))
        unsupported_value = getattr(detection, "unsupported_files", [])
        ignored_value = getattr(detection, "ignored_files", [])
        project_config_value = getattr(detection, "project_config_files", [])

        unsupported = self._flatten_language_mapping(
            unsupported_value
        )
        ignored = set(ignored_value or [])
        project_config = self._flatten_language_mapping(
            project_config_value
        )

        # On conserve les fichiers source reconnus et les fichiers non reconnus
        # pour rester compatible avec les runners d'agents existants. Les
        # fichiers explicitement ignorés et les configurations sont exclus.
        selected = (supported | unsupported) - ignored - project_config

        return {
            "detection": detection,
            "selected_paths": selected,
            "supported_paths": supported,
            "unsupported_paths": unsupported,
            "ignored_paths": ignored,
            "project_config_paths": project_config,
        }

    def get_commit_snapshot(
        self,
        repository_path: Path,
        commit_sha: str,
        include_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """Construit un snapshot de fichiers texte pour un commit."""
        repository_path = Path(repository_path).resolve()
        all_paths = self.get_commit_files(repository_path, commit_sha)
        detection_info = self._detect_source_paths(all_paths)

        all_paths_set = set(all_paths)
        changed_paths = set(include_paths or []) & all_paths_set
        selected_paths = (
            set(detection_info["selected_paths"]) | changed_paths
        )

        files: dict[str, str] = {}
        oversized_files: list[dict[str, Any]] = []
        binary_files: list[str] = []
        extraction_errors: list[dict[str, str]] = []

        for file_path in sorted(selected_paths):
            try:
                size = self.get_file_size(repository_path, commit_sha, file_path)
                if size > self.max_file_size_bytes:
                    oversized_files.append(
                        {
                            "path": file_path,
                            "size_bytes": size,
                            "limit_bytes": self.max_file_size_bytes,
                        }
                    )
                    continue

                try:
                    content = self.get_file_content(
                        repository_path,
                        commit_sha,
                        file_path,
                        max_size_bytes=self.max_file_size_bytes,
                    )
                except GitHubServiceError as exc:
                    if "Fichier binaire ignoré" in str(exc):
                        binary_files.append(file_path)
                        continue
                    raise
                files[file_path] = content
            except GitHubServiceError as exc:
                extraction_errors.append({"path": file_path, "error": str(exc)})

        files_by_language: dict[str, list[str]] = {}
        raw_mapping = getattr(detection_info["detection"], "files_by_language", {})
        if isinstance(raw_mapping, dict):
            for language, paths in raw_mapping.items():
                if isinstance(paths, str):
                    candidates = [paths]
                elif isinstance(paths, (list, tuple, set)):
                    candidates = list(paths)
                else:
                    candidates = []
                retained = sorted(path for path in candidates if path in files)
                if retained:
                    files_by_language[str(language)] = retained

        unsupported_files = sorted(
            path for path in detection_info["unsupported_paths"] if path in files
        )

        return {
            "commit_sha": commit_sha,
            "files": files,
            "all_file_paths": all_paths,
            "files_by_language": files_by_language,
            "unsupported_files": unsupported_files,
            "ignored_files": sorted(detection_info["ignored_paths"]),
            "project_config_files": sorted(detection_info["project_config_paths"]),
            "oversized_files": oversized_files,
            "binary_files": binary_files,
            "extraction_errors": extraction_errors,
            "total_files_in_commit": len(all_paths),
            "total_files_extracted": len(files),
        }

    def build_snapshots(
        self,
        repository_path: Path,
        base_sha: str,
        head_sha: str,
        include_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """Construit les snapshots BASE et HEAD pour les agents."""
        base_snapshot = self.get_commit_snapshot(
            repository_path, base_sha, include_paths=include_paths
        )
        head_snapshot = self.get_commit_snapshot(
            repository_path, head_sha, include_paths=include_paths
        )

        return {
            "base_sha": base_sha,
            "head_sha": head_sha,
            "base_files": base_snapshot["files"],
            "head_files": head_snapshot["files"],
            "base_snapshot": base_snapshot,
            "head_snapshot": head_snapshot,
        }

    def get_git_changed_files(
        self,
        repository_path: Path,
        base_sha: str,
        head_sha: str,
    ) -> list[dict[str, Any]]:
        """Détecte ajouts, modifications, suppressions et renommages via Git."""
        if not SHA_PATTERN.fullmatch(base_sha):
            raise ValueError("SHA BASE invalide.")
        if not SHA_PATTERN.fullmatch(head_sha):
            raise ValueError("SHA HEAD invalide.")

        output = self._run_git_bytes(
            Path(repository_path),
            "diff",
            "--name-status",
            "-z",
            "--find-renames",
            base_sha,
            head_sha,
        )
        tokens = output.split(b"\0")
        if tokens and tokens[-1] == b"":
            tokens.pop()

        changes: list[dict[str, Any]] = []
        index = 0
        while index < len(tokens):
            status_token = tokens[index].decode("ascii", errors="replace")
            index += 1
            status_code = status_token[:1]

            if status_code in {"R", "C"}:
                if index + 1 >= len(tokens):
                    raise GitHubServiceError(
                        "Sortie Git incomplète lors de l'analyse d'un renommage."
                    )
                old_path = tokens[index].decode("utf-8", errors="replace")
                new_path = tokens[index + 1].decode("utf-8", errors="replace")
                index += 2
                changes.append(
                    {
                        "filename": new_path,
                        "previous_filename": old_path,
                        "status": "renamed" if status_code == "R" else "copied",
                        "similarity": status_token[1:],
                    }
                )
            else:
                if index >= len(tokens):
                    raise GitHubServiceError(
                        "Sortie Git incomplète lors de l'analyse des modifications."
                    )
                path = tokens[index].decode("utf-8", errors="replace")
                index += 1
                status = {
                    "A": "added",
                    "M": "modified",
                    "D": "removed",
                    "T": "modified",
                    "U": "modified",
                }.get(status_code, "modified")
                changes.append(
                    {
                        "filename": path,
                        "previous_filename": None,
                        "status": status,
                    }
                )

        return changes

    def prepare_pull_request(
        self,
        pr_url: str,
        workspace_name: str | None = None,
    ) -> dict[str, Any]:
        """Exécute le workflow complet et retourne les données pour les agents.

        Cette méthode clone le dépôt, récupère les commits exacts, construit les
        snapshots BASE/HEAD et identifie les fichiers modifiés. Elle ne supprime
        pas automatiquement le workspace afin de permettre le diagnostic et la
        réutilisation par les étapes suivantes.
        """
        owner, repository, number = self.parse_pr_url(pr_url)
        pr = self.get_pull_request(owner, repository, number)
        api_changed_files = self.get_changed_files(owner, repository, number)

        cache_path = self._prepare_repository_cache(
            owner=owner,
            repository=repository,
            number=number,
            base_sha=pr["base_sha"],
            head_sha=pr["head_sha"],
            base_branch=pr["base_branch"],
        )
        repository_path = self._clone_from_repository_cache(
            cache_path=cache_path,
            owner=owner,
            repository=repository,
            base_sha=pr["base_sha"],
            workspace_name=workspace_name,
        )

        try:
            commits = self.fetch_pull_request_commits(
                repository_path=repository_path,
                number=number,
                base_sha=pr["base_sha"],
                head_sha=pr["head_sha"],
                base_branch=pr["base_branch"],
            )
            git_changed_files = self.get_git_changed_files(
                repository_path,
                commits["base_sha"],
                commits["head_sha"],
            )

            changed_paths = set()
            for change in git_changed_files:
                filename = change.get("filename")
                previous_filename = change.get("previous_filename")

                if filename:
                    changed_paths.add(filename)
                if previous_filename:
                    changed_paths.add(previous_filename)

            snapshots = self.build_snapshots(
                repository_path,
                commits["base_sha"],
                commits["head_sha"],
                include_paths=sorted(changed_paths),
            )
        except Exception:
            # Le workspace est conservé pour faciliter le diagnostic.
            raise

        normalized_api_changes = self.normalize_changed_files(api_changed_files)
        return {
            "pr": pr,
            "repository_path": repository_path,
            "base_sha": commits["base_sha"],
            "head_sha": commits["head_sha"],
            "base_files": snapshots["base_files"],
            "head_files": snapshots["head_files"],
            "base_snapshot": snapshots["base_snapshot"],
            "head_snapshot": snapshots["head_snapshot"],
            "changed_files": normalized_api_changes,
            "git_changed_files": git_changed_files,
            "files_by_language": snapshots["head_snapshot"]["files_by_language"],
            "unsupported_files": snapshots["head_snapshot"]["unsupported_files"],
        }

    def close(self) -> None:
        """Ferme la session HTTP."""
        self.session.close()
