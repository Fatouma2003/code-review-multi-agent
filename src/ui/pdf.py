"""Génération de rapports PDF professionnels à partir du DTO de présentation.

Le PDF est produit en mémoire à partir des rapports persistés ; aucun fichier source n'est
modifié ou écrasé. Les textes dynamiques des agents sont conservés fidèlement et signalés
comme non traduits lorsque la langue sélectionnée n'est pas le français.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from src.ui.messages import normalize_language, tr

try:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    PDF_AVAILABLE = True
except Exception:  # noqa: BLE001 - dépendance PDF optionnelle signalée par l'API
    PDF_AVAILABLE = False

PDF_SECTION_TYPES = ("global", "security", "debt", "dependency", "synthesis", "full")

PRIMARY = "#4F46E5"
PRIMARY_DARK = "#3730A3"
PRIMARY_SOFT = "#F4F2FF"
TEXT_DARK = "#111827"
TEXT_BODY = "#344054"
TEXT_MUTED = "#667085"
BORDER = "#E4E7EC"
SEVERITY_COLORS = {
    "critical": ("#FDE8E8", "#B42318"),
    "important": ("#FFF4E5", "#B54708"),
    "remark": ("#EEF2FF", "#4338CA"),
    "unknown": ("#F2F4F7", "#344054"),
}
SEVERITY_ORDER = ("critical", "important", "remark", "unknown")

_FONT_CACHE: dict[str, str] | None = None
_FONT_CANDIDATES = {
    "regular": (
        os.environ.get("CODEGUARD_PDF_FONT", ""),
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ),
    "bold": (
        os.environ.get("CODEGUARD_PDF_FONT_BOLD", ""),
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ),
}


class PdfUnavailableError(RuntimeError):
    """ReportLab ou les polices nécessaires ne sont pas disponibles."""


class PdfSectionError(ValueError):
    """Type de PDF demandé non autorisé."""


def _register_fonts() -> dict[str, str]:
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE
    if not PDF_AVAILABLE:
        _FONT_CACHE = {"regular": "Helvetica", "bold": "Helvetica-Bold", "family": "Helvetica"}
        return _FONT_CACHE
    regular_path = next(
        (path for path in _FONT_CANDIDATES["regular"] if path and Path(path).is_file()), None
    )
    bold_path = next(
        (path for path in _FONT_CANDIDATES["bold"] if path and Path(path).is_file()), None
    )
    if regular_path is None:
        _FONT_CACHE = {"regular": "Helvetica", "bold": "Helvetica-Bold", "family": "Helvetica"}
        return _FONT_CACHE
    registered = set(pdfmetrics.getRegisteredFontNames())
    regular_name = "CodeGuardSans"
    bold_name = "CodeGuardSansBold"
    try:
        if regular_name not in registered:
            pdfmetrics.registerFont(TTFont(regular_name, regular_path))
        if bold_path is None:
            bold_name = regular_name
        elif bold_name not in registered:
            pdfmetrics.registerFont(TTFont(bold_name, bold_path))
        pdfmetrics.registerFontFamily(
            "CodeGuardSans",
            normal=regular_name,
            bold=bold_name,
            italic=regular_name,
            boldItalic=bold_name,
        )
    except Exception as exc:  # noqa: BLE001 - repli Helvetica si police illisible
        raise PdfUnavailableError("Police PDF illisible.") from exc
    _FONT_CACHE = {"regular": regular_name, "bold": bold_name, "family": "CodeGuardSans"}
    return _FONT_CACHE


def _shape_arabic(text: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:  # noqa: BLE001 - repli sans façonnage si dépendance absente
        return text


def _pdf_text(text: Any, lang: str, *, technical: bool = False) -> str:
    value = str(text or "")
    if not value:
        return ""
    if normalize_language(lang) == "ar" and not technical:
        value = _shape_arabic(value)
    return escape(value).replace("\n", "<br/>")


def _clip(text: Any, limit: int = 1200) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def _style(
    *,
    name: str,
    font: str,
    size: float,
    leading: float,
    color: str = TEXT_BODY,
    align: int = TA_LEFT,
    space_after: float = 4,
    space_before: float = 0,
    left_indent: float = 0,
    right_indent: float = 0,
) -> ParagraphStyle:
    return ParagraphStyle(
        name,
        fontName=font,
        fontSize=size,
        leading=leading,
        textColor=colors.HexColor(color),
        alignment=align,
        spaceAfter=space_after,
        spaceBefore=space_before,
        leftIndent=left_indent,
        rightIndent=right_indent,
        splitLongWords=1,
    )


class _DocStyles:
    def __init__(self, lang: str) -> None:
        fonts = _register_fonts()
        self.lang = normalize_language(lang)
        rtl = self.lang == "ar"
        align = TA_RIGHT if rtl else TA_LEFT
        self.fonts = fonts
        self.align = align
        self.title = _style(
            name="cg-title",
            font=fonts["bold"],
            size=21,
            leading=26,
            color="#FFFFFF",
            align=align,
            space_after=2,
        )
        self.subtitle = _style(
            name="cg-subtitle",
            font=fonts["regular"],
            size=9.5,
            leading=13,
            color="#E0E7FF",
            align=align,
            space_after=0,
        )
        self.h1 = _style(
            name="cg-h1",
            font=fonts["bold"],
            size=14,
            leading=19,
            color=PRIMARY_DARK,
            align=align,
            space_before=10,
            space_after=6,
        )
        self.h2 = _style(
            name="cg-h2",
            font=fonts["bold"],
            size=11.5,
            leading=15,
            color=TEXT_DARK,
            align=align,
            space_before=8,
            space_after=4,
        )
        self.body = _style(
            name="cg-body",
            font=fonts["regular"],
            size=10,
            leading=14.5,
            color=TEXT_BODY,
            align=align,
            space_after=4,
        )
        self.body_strong = _style(
            name="cg-body-strong",
            font=fonts["bold"],
            size=10,
            leading=14.5,
            color=TEXT_DARK,
            align=align,
            space_after=4,
        )
        self.muted = _style(
            name="cg-muted",
            font=fonts["regular"],
            size=8.5,
            leading=12,
            color=TEXT_MUTED,
            align=align,
            space_after=3,
        )
        self.source = _style(
            name="cg-source",
            font=fonts["regular"],
            size=9,
            leading=13,
            color=TEXT_BODY,
            align=TA_LEFT,
            space_after=3,
            left_indent=8,
            right_indent=8,
        )
        self.tech = _style(
            name="cg-tech",
            font=fonts["regular"],
            size=8,
            leading=11,
            color=TEXT_BODY,
            align=TA_LEFT,
            space_after=2,
        )
        self.tech_muted = _style(
            name="cg-tech-muted",
            font=fonts["regular"],
            size=8,
            leading=11,
            color=TEXT_MUTED,
            align=TA_LEFT,
            space_after=2,
        )
        self.badge = _style(
            name="cg-badge",
            font=fonts["bold"],
            size=8,
            leading=10,
            color=TEXT_DARK,
            align=TA_CENTER,
            space_after=0,
        )
        self.card_title = _style(
            name="cg-card-title",
            font=fonts["bold"],
            size=10.5,
            leading=14,
            color=TEXT_DARK,
            align=TA_LEFT if rtl else align,
            space_after=2,
        )
        self.label = _style(
            name="cg-label",
            font=fonts["bold"],
            size=8.5,
            leading=11,
            color=TEXT_MUTED,
            align=align,
            space_after=1,
        )
        self.cell = _style(
            name="cg-cell",
            font=fonts["regular"],
            size=8.5,
            leading=12,
            color=TEXT_BODY,
            align=align,
            space_after=0,
        )



def _p(
    text: Any,
    style: ParagraphStyle,
    lang: str,
    *,
    technical: bool = False,
) -> Paragraph:
    return Paragraph(_pdf_text(text, lang, technical=technical), style)


def _header(story: list[Any], styles: _DocStyles, lang: str, title: str, subtitle: str) -> None:
    header = Table(
        [
            [_p(title, styles.title, lang)],
            [_p(subtitle, styles.subtitle, lang)],
        ],
        colWidths=[180 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PRIMARY)),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, 0), 14),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 0),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 12),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 8))


def _meta_table(
    story: list[Any],
    styles: _DocStyles,
    lang: str,
    rows: list[tuple[str, Any]],
) -> None:
    data = []
    for label, value in rows:
        if not str(value or "").strip():
            continue
        value_cell = _p(value, styles.tech, lang, technical=True)
        label_cell = _p(label, styles.label, lang)
        data.append([value_cell, label_cell] if lang == "ar" else [label_cell, value_cell])
    if not data:
        return
    widths = [42 * mm, 138 * mm] if lang != "ar" else [138 * mm, 42 * mm]
    table = Table(data, colWidths=widths)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(BORDER)),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor(BORDER)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 6))


def _summary_box(
    story: list[Any],
    styles: _DocStyles,
    lang: str,
    status_label: str,
    summary_text: str,
    recommendation: str,
    counts: dict[str, Any],
) -> None:
    active_line = tr(
        lang,
        "overall.summary",
        total=counts.get("total", 0),
        critical=counts.get("critical", 0),
        important=counts.get("important", 0),
        remarks=counts.get("remarks", 0),
    )
    content = [
        [_p(status_label, styles.h2, lang)],
        [_p(summary_text, styles.body, lang)],
        [_p(active_line, styles.body, lang)],
        *[[_p(line, styles.muted, lang)] for line in _scope_lines(lang, counts)],
        [_p(tr(lang, "pdf.recommendation"), styles.label, lang)],
        [_p(recommendation, styles.body_strong, lang)],
    ]
    box = Table(content, colWidths=[180 * mm])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PRIMARY_SOFT)),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#C7D2FE")),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("TOPPADDING", (0, 1), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 2),
            ]
        )
    )
    story.append(box)
    story.append(Spacer(1, 8))


def _scope_lines(lang: str, counts: dict[str, Any]) -> list[str]:
    return [
        tr(
            lang,
            "scope.active_line",
            active=counts.get("total", 0),
            new=counts.get("new", 0),
            modified=counts.get("modified", 0),
        ),
        tr(lang, "scope.fixed_line", fixed=counts.get("fixed", 0)),
        tr(lang, "scope.existing_line", existing=counts.get("existing", 0)),
        tr(lang, "scope.unknown_line", unknown=counts.get("unknown_scope", 0)),
    ]


def _coverage_block(
    story: list[Any], styles: _DocStyles, lang: str, coverage: dict[str, Any] | None
) -> None:
    if not isinstance(coverage, dict) or not coverage.get("available"):
        return
    story.append(_p(tr(lang, "pdf.coverage"), styles.h1, lang))
    unavailable = tr(lang, "coverage.unavailable")
    for agent in coverage.get("agents") or []:
        label = tr(lang, str(agent.get("agent_label_key") or "agent.unknown"))
        status_label = tr(lang, f"report.status.{agent.get('status', 'missing')}")
        files_value = agent.get("files_analyzed")
        files_text = unavailable if files_value is None else files_value
        parts = [
            f"{label} — {status_label}",
            f"{tr(lang, 'coverage.files_analyzed')}: {files_text}",
        ]
        unsupported = agent.get("unsupported_languages")
        if unsupported:
            if isinstance(unsupported, list):
                unsupported_text = ", ".join(str(item) for item in unsupported)
                parts.append(
                    f"{tr(lang, 'coverage.unsupported_languages')}: {unsupported_text}"
                )
            else:
                parts.append(f"{tr(lang, 'coverage.unsupported_languages')}: {unsupported}")
        story.append(_p(" · ".join(parts), styles.body, lang))
        for limitation in agent.get("limitations") or []:
            story.append(_p("• " + str(limitation), styles.muted, lang, technical=lang != "fr"))
    review = coverage.get("review") or {}
    if isinstance(review, dict) and review.get("limitations"):
        story.append(_p(tr(lang, "pdf.coverage_limitations"), styles.label, lang))
        for item in review["limitations"]:
            story.append(_p("• " + str(item), styles.muted, lang, technical=lang != "fr"))
    story.append(Spacer(1, 6))


def _categories_table(
    story: list[Any], styles: _DocStyles, lang: str, categories: list[dict[str, Any]]
) -> None:
    if not categories:
        return
    story.append(_p(tr(lang, "pdf.categories"), styles.h1, lang))
    for category in categories:
        title = f"{category.get('label', '')} — {category.get('state_label', '')}"
        story.append(_p(title, styles.h2, lang))
        story.append(_p(category.get("summary", ""), styles.body, lang))


def _severity_badge(
    styles: _DocStyles, lang: str, severity: str, label: str
) -> Table:
    bg, fg = SEVERITY_COLORS.get(severity, SEVERITY_COLORS["unknown"])
    badge_style = ParagraphStyle(
        f"cg-badge-{severity}",
        parent=styles.badge,
        textColor=colors.HexColor(fg),
    )
    table = Table([[_p(label, badge_style, lang)]], colWidths=[27 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor(fg)),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    return table


def _issue_block(
    styles: _DocStyles,
    lang: str,
    issue: dict[str, Any],
    *,
    include_evidence: bool = False,
) -> list[Any]:
    badge = _severity_badge(
        styles,
        lang,
        issue.get("severity", "unknown"),
        issue.get("severity_label", ""),
    )
    title = _p(issue.get("title", ""), styles.card_title, lang, technical=True)
    if lang == "ar":
        header_row = [title, badge]
        widths = [153 * mm, 27 * mm]
    else:
        header_row = [badge, title]
        widths = [27 * mm, 153 * mm]
    header = Table([header_row], colWidths=widths)
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    blocks: list[Any] = [header]
    location_parts: list[str] = []
    if issue.get("file"):
        location = str(issue["file"])
        if issue.get("line"):
            location += f":{issue['line']}"
            if issue.get("end_line"):
                location += f"-{issue['end_line']}"
        location_parts.append(location)
    meta_bits = []
    if issue.get("id"):
        meta_bits.append(f"#{issue['id']}")
    if issue.get("status_label"):
        meta_bits.append(str(issue["status_label"]))
    if issue.get("agent_label"):
        meta_bits.append(str(issue["agent_label"]))
    if issue.get("category_label"):
        meta_bits.append(str(issue["category_label"]))
    if location_parts:
        blocks.append(_p(location_parts[0], styles.tech_muted, lang, technical=True))
    if meta_bits:
        blocks.append(_p(" · ".join(meta_bits), styles.muted, lang))
    blocks.append(Spacer(1, 2))
    has_evidence = bool(
        issue.get("evidence") or issue.get("base_state") or issue.get("head_state")
    )
    if include_evidence and has_evidence:
        blocks.append(_p(tr(lang, "pdf.evidence_label"), styles.label, lang))
        if issue.get("evidence"):
            blocks.append(_p(_clip(issue["evidence"], 700), styles.tech, lang, technical=True))
        if issue.get("base_state") or issue.get("head_state"):
            base_state = issue.get("base_state") or "—"
            head_state = issue.get("head_state") or "—"
            blocks.append(
                _p(
                    f"{tr(lang, 'pdf.base_head')}: {base_state} → {head_state}",
                    styles.tech,
                    lang,
                    technical=True,
                )
            )
    blocks.append(_p(tr(lang, "pdf.interpretation_label"), styles.label, lang))
    blocks.append(_p(issue.get("explanation", ""), styles.body, lang))
    if issue.get("source_description"):
        source = _clip(issue["source_description"], 1200)
        note = tr(lang, "note.original_text") if lang != "fr" else ""
        label = tr(lang, "pdf.source_detail")
        if note:
            blocks.append(_p(f"{label} ({note})", styles.label, lang))
        else:
            blocks.append(_p(label, styles.label, lang))
        blocks.append(_p(source, styles.source, lang, technical=lang != "fr"))
    if issue.get("source_impact"):
        blocks.append(_p(issue["source_impact"], styles.source, lang, technical=lang != "fr"))
    blocks.append(_p(tr(lang, "pdf.consequence"), styles.label, lang))
    blocks.append(_p(issue.get("consequence", ""), styles.body, lang))
    blocks.append(_p(tr(lang, "pdf.recommendation_item"), styles.label, lang))
    blocks.append(_p(issue.get("recommendation", ""), styles.body, lang))
    if issue.get("recommendation_is_generic"):
        blocks.append(_p(tr(lang, "pdf.generic_recommendation"), styles.muted, lang))
    if issue.get("recommendation_original") and not issue.get("recommendation_is_original"):
        note = tr(lang, "note.original_text") if lang != "fr" else ""
        label = tr(lang, "pdf.original_recommendation")
        if note:
            blocks.append(_p(f"{label} ({note})", styles.label, lang))
        else:
            blocks.append(_p(label, styles.label, lang))
        blocks.append(
            _p(issue["recommendation_original"], styles.source, lang, technical=lang != "fr")
        )
    blocks.append(Spacer(1, 7))
    return blocks


def _compact_findings(
    story: list[Any],
    styles: _DocStyles,
    lang: str,
    findings: list[dict[str, Any]],
) -> None:
    for finding in findings:
        location = str(finding.get("file") or "")
        if finding.get("line"):
            location += f":{finding['line']}"
        line = " · ".join(
            part
            for part in (
                str(finding.get("status_label") or ""),
                str(finding.get("severity_label") or ""),
                str(finding.get("title") or ""),
                location,
            )
            if part
        )
        story.append(_p("• " + line, styles.muted, lang, technical=True))


def _section_block(
    story: list[Any],
    styles: _DocStyles,
    lang: str,
    section: dict[str, Any],
    *,
    include_all_findings: bool = True,
) -> None:
    story.append(_p(section.get("title", ""), styles.h1, lang))
    if section.get("description"):
        story.append(_p(section["description"], styles.muted, lang))
    story.append(
        _p(
            f"{section.get('status_label', '')} — {section.get('agent_status_label', '')}",
            styles.body_strong,
            lang,
        )
    )
    story.append(_p(section.get("summary", ""), styles.body, lang))
    if section.get("translation_note"):
        story.append(_p(section["translation_note"], styles.muted, lang))
    counts = section.get("counts") or {}
    for line in _scope_lines(lang, counts):
        story.append(_p(line, styles.muted, lang))
    _coverage_block(story, styles, lang, section.get("coverage"))
    decision = section.get("decision_label")
    risk = section.get("risk_label")
    if decision or risk:
        parts = []
        if decision:
            parts.append(str(decision))
        if risk:
            parts.append(str(risk))
        story.append(_p(" · ".join(parts), styles.body_strong, lang))
    for risk_text in section.get("key_risks") or []:
        story.append(_p("• " + str(risk_text), styles.source, lang, technical=lang != "fr"))
    for strength in section.get("strengths") or []:
        story.append(_p("• " + str(strength), styles.source, lang, technical=lang != "fr"))
    findings = section.get("findings") or []
    active = [item for item in findings if item.get("scope") == "active"]
    others = [item for item in findings if item.get("scope") != "active"]
    if include_all_findings:
        if active:
            for finding in active:
                story.extend(_issue_block(styles, lang, finding))
        else:
            story.append(_p(tr(lang, "report.no_active_findings"), styles.body, lang))
        if others:
            story.append(_p(tr(lang, "pdf.other_findings"), styles.h2, lang))
            _compact_findings(story, styles, lang, others)
    if section.get("recommendations"):
        story.append(_p(tr(lang, "pdf.recommendations"), styles.h2, lang))
        for recommendation in section["recommendations"]:
            story.append(
                _p("• " + str(recommendation), styles.source, lang, technical=lang != "fr")
            )
    files = section.get("files") or []
    if files:
        story.append(_p(tr(lang, "pdf.files"), styles.label, lang))
        for path in files[:30]:
            story.append(_p("• " + str(path), styles.tech, lang, technical=True))
        if len(files) > 30:
            story.append(
                _p(
                    tr(lang, "pdf.more_files", count=len(files) - 30),
                    styles.tech_muted,
                    lang,
                    technical=True,
                )
            )
    story.append(Spacer(1, 6))


def _technical_block(
    story: list[Any],
    styles: _DocStyles,
    lang: str,
    technical: dict[str, Any],
    sections: list[dict[str, Any]] | None = None,
) -> None:
    story.append(_p(tr(lang, "pdf.technical"), styles.h1, lang))
    rows: list[tuple[str, Any]] = []
    if technical.get("base_commit") or technical.get("head_commit"):
        rows.append(
            (
                "BASE / HEAD",
                tr(
                    lang,
                    "pdf.base_head",
                    base=str(technical.get("base_commit") or "—"),
                    head=str(technical.get("head_commit") or "—"),
                ),
            )
        )
    if technical.get("changed_files_count") is not None:
        rows.append((tr(lang, "pdf.changed_files"), technical["changed_files_count"]))
    rows.append((tr(lang, "pdf.llm_calls"), technical.get("llm_calls", 0)))
    if technical.get("agent_ids"):
        rows.append(
            (
                tr(lang, "pdf.agents"),
                ", ".join(str(item) for item in technical["agent_ids"]),
            )
        )
    if technical.get("degraded_agents_labels"):
        rows.append(
            (
                tr(lang, "pdf.partial_agents"),
                ", ".join(technical["degraded_agents_labels"]),
            )
        )
    if sections:
        rows.append(
            (
                tr(lang, "pdf.reports_status"),
                ", ".join(f"{item.get('key')}={item.get('status')}" for item in sections),
            )
        )
    data = []
    for label, value in rows:
        value_cell = _p(value, styles.tech, lang, technical=True)
        label_cell = _p(label, styles.label, lang)
        data.append([value_cell, label_cell] if lang == "ar" else [label_cell, value_cell])
    if data:
        widths = [42 * mm, 138 * mm] if lang != "ar" else [138 * mm, 42 * mm]
        table = Table(data, colWidths=widths)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFC")),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(BORDER)),
                    ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor(BORDER)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)
    story.append(_p(tr(lang, "pdf.limitation_note"), styles.muted, lang))
    story.append(_p(tr(lang, "pdf.generated_by"), styles.muted, lang))


def _make_footer(lang: str, fonts: dict[str, str]):
    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        page_label = tr(lang, "pdf.page", page=canvas.getPageNumber())
        if normalize_language(lang) == "ar":
            page_label = _shape_arabic(page_label)
        canvas.setFont(fonts["regular"], 8)
        canvas.setFillColor(colors.HexColor(TEXT_MUTED))
        canvas.drawCentredString(A4[0] / 2, 10 * mm, page_label)
        canvas.setStrokeColor(colors.HexColor(BORDER))
        canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        canvas.restoreState()

    return footer


def _build_document(
    story: list[Any],
    language: str,
    title: str,
) -> bytes:
    if not PDF_AVAILABLE:
        raise PdfUnavailableError("ReportLab n'est pas disponible.")
    fonts = _register_fonts()
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=title,
        author="CodeGuard AI",
    )
    footer = _make_footer(language, fonts)
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _base_meta_rows(presentation: dict[str, Any], lang: str) -> list[tuple[str, Any]]:
    project = presentation.get("project") or {}
    rows = [
        (tr(lang, "pdf.project"), presentation.get("project_name") or project.get("name") or "—"),
        (tr(lang, "pdf.pull_request"), presentation.get("pr_url") or "—"),
        (tr(lang, "pdf.date"), presentation.get("date") or "—"),
    ]
    return rows


def build_full_pdf(presentation: dict[str, Any], language: str = "fr") -> bytes:
    lang = normalize_language(language)
    styles = _DocStyles(lang)
    story: list[Any] = []
    _header(story, styles, lang, tr(lang, "pdf.title"), tr(lang, "pdf.subtitle"))
    _meta_table(story, styles, lang, _base_meta_rows(presentation, lang))
    _summary_box(
        story,
        styles,
        lang,
        str(presentation.get("status_label") or ""),
        str(presentation.get("summary_text") or ""),
        str(presentation.get("recommendation") or ""),
        presentation.get("summary") or {},
    )
    _categories_table(story, styles, lang, presentation.get("categories") or [])
    _coverage_block(story, styles, lang, presentation.get("coverage"))
    story.append(_p(tr(lang, "pdf.issues"), styles.h1, lang))
    issues = presentation.get("issues") or []
    active = [item for item in issues if item.get("scope") == "active"]
    others = [item for item in issues if item.get("scope") != "active"]
    if active:
        for severity in SEVERITY_ORDER:
            group = [item for item in active if item.get("severity") == severity]
            if not group:
                continue
            first = group[0]
            hint = first.get("severity_hint") or ""
            heading = f"{first.get('severity_label', severity)} — {hint}" if hint else str(
                first.get("severity_label", severity)
            )
            story.append(_p(heading, styles.h2, lang))
            for issue in group:
                for block in _issue_block(styles, lang, issue, include_evidence=True):
                    story.append(block)
    else:
        story.append(_p(tr(lang, "pdf.no_active"), styles.body, lang))
    if others:
        counts = presentation.get("summary") or {}
        story.append(_p(tr(lang, "pdf.other_findings"), styles.h2, lang))
        for line in _scope_lines(lang, counts):
            story.append(_p(line, styles.body, lang))
        story.append(_p(tr(lang, "pdf.limitation_note"), styles.muted, lang))
    sections = presentation.get("reports") or []
    synthesis = next((item for item in sections if item.get("key") == "synthesis"), None)
    story.append(_p(tr(lang, "pdf.final_synthesis"), styles.h1, lang))
    if synthesis:
        if synthesis.get("source_summary") and lang == "fr":
            story.append(_p(synthesis["source_summary"], styles.body, lang))
        else:
            story.append(_p(synthesis.get("summary", ""), styles.body, lang))
            if synthesis.get("source_summary"):
                note = tr(lang, "note.original_text") if lang != "fr" else ""
                label = tr(lang, "pdf.source_detail")
                title_text = f"{label} ({note})" if note else label
                story.append(_p(title_text, styles.label, lang))
                story.append(
                    _p(synthesis["source_summary"], styles.source, lang, technical=lang != "fr")
                )
        if synthesis.get("decision_label") or synthesis.get("risk_label"):
            parts = [
                part
                for part in (synthesis.get("decision_label"), synthesis.get("risk_label"))
                if part
            ]
            story.append(_p(" · ".join(str(item) for item in parts), styles.body_strong, lang))
        if synthesis.get("key_risks"):
            story.append(_p(tr(lang, "pdf.key_risks"), styles.h2, lang))
            for item in synthesis["key_risks"]:
                story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
        if synthesis.get("strengths"):
            story.append(_p(tr(lang, "pdf.strengths"), styles.h2, lang))
            for item in synthesis["strengths"]:
                story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
        if synthesis.get("recommendations"):
            story.append(_p(tr(lang, "pdf.recommendations"), styles.h2, lang))
            for item in synthesis["recommendations"]:
                story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
        if synthesis.get("translation_note"):
            story.append(_p(synthesis["translation_note"], styles.muted, lang))
    else:
        story.append(_p(tr(lang, "report.unavailable"), styles.body, lang))
    story.append(Spacer(1, 4))
    _technical_block(story, styles, lang, presentation.get("technical") or {}, sections)
    return _build_document(story, lang, tr(lang, "pdf.title"))


def _section_pdf(presentation: dict[str, Any], language: str, section_key: str) -> bytes:
    lang = normalize_language(language)
    sections = presentation.get("reports") or []
    section = next((item for item in sections if item.get("key") == section_key), None)
    if section is None:
        raise PdfSectionError("Rapport demandé introuvable dans la présentation.")
    styles = _DocStyles(lang)
    story: list[Any] = []
    _header(story, styles, lang, str(section.get("title") or ""), tr(lang, "pdf.subtitle"))
    _meta_table(story, styles, lang, _base_meta_rows(presentation, lang))
    story.append(_p(str(section.get("title") or ""), styles.h1, lang))
    if section.get("description"):
        story.append(_p(section["description"], styles.muted, lang))
    story.append(
        _p(
            f"{section.get('status_label', '')} — {section.get('agent_status_label', '')}",
            styles.body_strong,
            lang,
        )
    )
    story.append(_p(section.get("summary", ""), styles.body, lang))
    if section.get("source_summary") and lang != "fr":
        note = tr(lang, "note.original_text")
        story.append(_p(f"{tr(lang, 'pdf.source_detail')} ({note})", styles.label, lang))
        story.append(
            _p(section["source_summary"], styles.source, lang, technical=True)
        )
    if section.get("translation_note"):
        story.append(_p(section["translation_note"], styles.muted, lang))
    counts = section.get("counts") or {}
    story.append(
        _p(
            tr(
                lang,
                "overall.summary",
                total=counts.get("total", 0),
                critical=counts.get("critical", 0),
                important=counts.get("important", 0),
                remarks=counts.get("remarks", 0),
            ),
            styles.body,
            lang,
        )
    )
    for line in _scope_lines(lang, counts):
        story.append(_p(line, styles.muted, lang))
    if section.get("global_counts"):
        global_counts = section["global_counts"]
        story.append(
            _p(
                tr(
                    lang,
                    "scope.global_line",
                    active=global_counts.get("total", 0),
                    fixed=global_counts.get("fixed", 0),
                    existing=global_counts.get("existing", 0),
                    unknown=global_counts.get("unknown_scope", 0),
                    all=global_counts.get("all", 0),
                ),
                styles.muted,
                lang,
            )
        )
    _coverage_block(story, styles, lang, section.get("coverage"))
    if section.get("decision_label") or section.get("risk_label"):
        parts = [
            part
            for part in (section.get("decision_label"), section.get("risk_label"))
            if part
        ]
        story.append(_p(" · ".join(str(item) for item in parts), styles.body_strong, lang))
    if section.get("key_risks"):
        story.append(_p(tr(lang, "pdf.key_risks"), styles.h2, lang))
        for item in section["key_risks"]:
            story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
    if section.get("strengths"):
        story.append(_p(tr(lang, "pdf.strengths"), styles.h2, lang))
        for item in section["strengths"]:
            story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
    findings = section.get("findings") or []
    active = [item for item in findings if item.get("scope") == "active"]
    others = [item for item in findings if item.get("scope") != "active"]
    story.append(_p(tr(lang, "pdf.issues"), styles.h1, lang))
    if active:
        for severity in SEVERITY_ORDER:
            group = [item for item in active if item.get("severity") == severity]
            if not group:
                continue
            first = group[0]
            hint = first.get("severity_hint") or ""
            heading = f"{first.get('severity_label', severity)} — {hint}" if hint else str(
                first.get("severity_label", severity)
            )
            story.append(_p(heading, styles.h2, lang))
            for issue in group:
                for block in _issue_block(styles, lang, issue, include_evidence=True):
                    story.append(block)
    else:
        story.append(_p(tr(lang, "report.no_active_findings"), styles.body, lang))
    if others:
        story.append(_p(tr(lang, "pdf.other_findings"), styles.h2, lang))
        _compact_findings(story, styles, lang, others)
    if section.get("recommendations"):
        story.append(_p(tr(lang, "pdf.recommendations"), styles.h2, lang))
        for item in section["recommendations"]:
            story.append(_p("• " + str(item), styles.source, lang, technical=lang != "fr"))
    files = section.get("files") or []
    if files:
        story.append(_p(tr(lang, "pdf.files"), styles.label, lang))
        for path in files[:50]:
            story.append(_p("• " + str(path), styles.tech, lang, technical=True))
        if len(files) > 50:
            story.append(
                _p(
                    tr(lang, "pdf.more_files", count=len(files) - 50),
                    styles.tech_muted,
                    lang,
                    technical=True,
                )
            )
    story.append(Spacer(1, 4))
    _technical_block(story, styles, lang, presentation.get("technical") or {}, sections)
    section_tech = section.get("technical") or {}
    if section_tech.get("agent_ids"):
        story.append(
            _p(
                " · ".join(str(item) for item in section_tech["agent_ids"]),
                styles.tech_muted,
                lang,
                technical=True,
            )
        )
    return _build_document(story, lang, str(section.get("title") or tr(lang, "pdf.title")))


def generate_pdf(
    presentation: dict[str, Any], language: str = "fr", section: str = "full"
) -> bytes:
    """Retourne les octets PDF pour ``full`` ou une section autorisée."""
    if section not in PDF_SECTION_TYPES:
        raise PdfSectionError("Type de PDF non autorisé.")
    if not PDF_AVAILABLE:
        raise PdfUnavailableError("ReportLab n'est pas disponible.")
    if section == "full":
        return build_full_pdf(presentation, language)
    return _section_pdf(presentation, language, section)


__all__ = [
    "PDF_AVAILABLE",
    "PDF_SECTION_TYPES",
    "PdfSectionError",
    "PdfUnavailableError",
    "generate_pdf",
]
