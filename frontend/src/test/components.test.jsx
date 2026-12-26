import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import SeverityBadge from '../components/common/SeverityBadge';
import StatusBadge from '../components/common/StatusBadge';
import IssueCard from '../components/issues/IssueCard';
import NotificationSection from '../components/notifications/NotificationSection';
import NotificationStatus from '../components/notifications/NotificationStatus';
import ReportSection from '../components/reports/ReportSection';
import CoverageBlock from '../components/reports/CoverageBlock';
import TechnicalDetails from '../components/reports/TechnicalDetails';
import StageProgress from '../components/review/StageProgress';
import { reviewFixture } from './fixtures';
import { renderWithRouter } from './helpers';

describe('badges et états', () => {
  it('traduit les gravités sans en inventer', () => {
    const { rerender } = render(<SeverityBadge severity="critical" />);
    expect(screen.getByText('Critique')).toBeInTheDocument();
    rerender(<SeverityBadge severity="important" />);
    expect(screen.getByText('Important')).toBeInTheDocument();
    rerender(<SeverityBadge severity="remark" />);
    expect(screen.getByText('Remarque')).toBeInTheDocument();
    rerender(<SeverityBadge severity="unknown" />);
    expect(screen.getByText('Non classé')).toBeInTheDocument();
  });

  it('affiche les statuts avec un libellé explicite', () => {
    const { rerender } = render(<StatusBadge status="attention_required" />);
    expect(screen.getByText('Attention requise')).toBeInTheDocument();
    rerender(<StatusBadge status="done" />);
    expect(screen.getByText('Terminée')).toBeInTheDocument();
    rerender(<StatusBadge status="error" />);
    expect(screen.getByText('Analyse en erreur')).toBeInTheDocument();
    rerender(<StatusBadge status="failed" label="Échec personnalisé" />);
    expect(screen.getByText('Échec personnalisé')).toBeInTheDocument();
  });
});

describe('StageProgress', () => {
  const stages = [
    { key: 'fetch_code', label: 'Récupération du code', status: 'done', status_label: 'Terminée' },
    { key: 'dependency_analysis', label: 'Analyse des dépendances', status: 'in_progress', status_label: 'En cours' },
    { key: 'quality_analysis', label: 'Analyse de la qualité du code', status: 'pending' },
    { key: 'security_analysis', label: 'Analyse de sécurité', status: 'pending' },
    { key: 'final_report', label: 'Rapport final', status: 'pending' },
    { key: 'email_notification', label: 'Notification email', status: 'skipped', status_label: 'Non demandée' },
  ];

  it('respecte strictement les statuts réels sans marquer les étapes en attente comme terminées', () => {
    const { container } = render(<StageProgress stages={stages} progress={25} />);

    const statusOf = (key) => container.querySelector(`[data-stage="${key}"]`).getAttribute('data-stage-status');
    expect(statusOf('fetch_code')).toBe('done');
    expect(statusOf('dependency_analysis')).toBe('in_progress');
    expect(statusOf('quality_analysis')).toBe('pending');
    expect(statusOf('security_analysis')).toBe('pending');
    expect(statusOf('final_report')).toBe('pending');
    expect(statusOf('email_notification')).toBe('skipped');

    const pendingFinal = container.querySelector('[data-stage="final_report"]');
    expect(pendingFinal.textContent).toContain('En attente');
    expect(pendingFinal.textContent).not.toContain('Terminée');

    expect(screen.getByText('25%')).toBeInTheDocument();
    expect(screen.getByText('Récupération du code')).toBeInTheDocument();
  });

  it('n’affiche pas de barre de progression sans valeur numérique réelle', () => {
    render(<StageProgress stages={stages} progress={null} />);
    expect(screen.queryByText(/%$/)).not.toBeInTheDocument();
  });

  it('signale une étape en erreur', () => {
    const { container } = render(
      <StageProgress stages={[{ key: 'fetch_code', label: 'Récupération du code', status: 'failed' }]} />,
    );
    const step = container.querySelector('[data-stage="fetch_code"]');
    expect(step).toHaveAttribute('data-stage-status', 'failed');
    expect(step.textContent).toContain('Échouée');
  });
});

describe('notifications', () => {
  it('affiche la section de notification décochée avec email facultatif', () => {
    render(
      <NotificationSection
        enabled={false}
        onEnabledChange={() => {}}
        email=""
        onEmailChange={() => {}}
        smtpConfigured
      />,
    );
    const checkbox = screen.getByRole('checkbox', {
      name: /M’envoyer un email lorsque l’analyse est terminée/,
    });
    expect(checkbox).not.toBeChecked();
    expect(screen.getByLabelText(/Adresse email/)).toHaveValue('');
    expect(screen.getByText(/Aucun email ne sera envoyé/)).toBeInTheDocument();
    expect(screen.queryByText(/configuration SMTP active/)).not.toBeInTheDocument();
  });

  it('désactive la notification lorsque SMTP n’est pas configuré', () => {
    render(
      <NotificationSection
        enabled
        onEnabledChange={() => {}}
        email="dev@example.com"
        onEmailChange={() => {}}
        smtpConfigured={false}
      />,
    );
    const checkbox = screen.getByRole('checkbox', { name: /M’envoyer un email/ });
    expect(checkbox).not.toBeChecked();
    expect(checkbox).toBeDisabled();
    expect(screen.getByLabelText(/Adresse email/)).toBeDisabled();
    expect(screen.getByText(/ne peut pas être activée/)).toBeInTheDocument();
    expect(screen.getByText(/lancer l’analyse/)).toBeInTheDocument();
  });

  it('affiche l’état réel de la notification', () => {
    const { rerender } = render(<NotificationStatus notification={{ requested: false, status: 'skipped' }} />);
    expect(screen.getByText('Notification email non demandée')).toBeInTheDocument();

    rerender(
      <NotificationStatus
        notification={{
          requested: true,
          status: 'sending',
          status_label: 'Envoi en cours',
          email_masked: 'de***@example.com',
          error: null,
        }}
      />,
    );
    expect(screen.getByText('Envoi en cours')).toBeInTheDocument();
    expect(screen.getByText('de***@example.com')).toBeInTheDocument();

    rerender(
      <NotificationStatus
        notification={{
          requested: true,
          status: 'failed',
          status_label: 'Échec d’envoi',
          email_masked: 'de***@example.com',
          error: 'Serveur SMTP indisponible',
        }}
      />,
    );
    expect(screen.getByText('Échec d’envoi')).toBeInTheDocument();
    expect(screen.getByText('Serveur SMTP indisponible')).toBeInTheDocument();
  });
});

describe('IssueCard', () => {
  it('affiche l’identifiant visible, le statut et sépare preuve, interprétation et recommandation', () => {
    const { container } = render(<IssueCard issue={reviewFixture.issues[0]} />);
    const card = container.querySelector('[data-issue-id="sec-1"]');
    expect(card).not.toBeNull();
    expect(card.getAttribute('data-issue-status')).toBe('new');
    expect(card.textContent).toContain('#sec-1');
    expect(card.querySelector('[data-status-badge="new"]').textContent).toContain('Nouveau');

    const evidence = card.querySelector('[data-source-block="evidence"]');
    const interpretation = card.querySelector('[data-source-block="interpretation"]');
    const recommendation = card.querySelector('[data-source-block="recommendation"]');
    expect(evidence.textContent).toContain('cursor.execute');
    expect(interpretation.textContent).toContain(
      'Une entrée utilisateur est insérée directement dans une requête SQL.',
    );
    expect(interpretation.textContent).toContain(
      'Un attaquant pourrait lire ou modifier des données sensibles.',
    );
    expect(recommendation.textContent).toContain('Utilisez des requêtes paramétrées.');
    expect(evidence.textContent).not.toContain('Utilisez des requêtes paramétrées.');
    expect(interpretation.textContent).not.toContain('Utilisez des requêtes paramétrées.');
  });

  it('signale une recommandation générique et l’absence de preuve sans rien inventer', () => {
    const { container } = render(
      <IssueCard
        issue={{
          ...reviewFixture.issues[1],
          evidence: null,
          recommendation: 'Recommandation générique.',
          recommendation_is_generic: true,
        }}
      />,
    );
    expect(container.querySelector('[data-source-block="evidence"]').textContent).toContain(
      'Aucune preuve détaillée fournie pour ce constat.',
    );
    expect(container.textContent).toContain(
      'Recommandation générique : aucune recommandation spécifique de l’agent n’est disponible.',
    );
  });

  it('présente l’explication, la conséquence, la recommandation et l’agent', () => {
    render(<IssueCard issue={reviewFixture.issues[0]} />);
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.getByText('Critique')).toBeInTheDocument();
    expect(screen.getByText('src/app.py:20')).toBeInTheDocument();
    expect(screen.getByText('Agent Sécurité')).toBeInTheDocument();
    expect(screen.getByText('semgrep')).toBeInTheDocument();
    expect(screen.getByText('Une entrée utilisateur est insérée directement dans une requête SQL.')).toBeInTheDocument();
    expect(screen.getByText('Un attaquant pourrait lire ou modifier des données sensibles.')).toBeInTheDocument();
    expect(screen.getByText('Utilisez des requêtes paramétrées.')).toBeInTheDocument();
  });

  it('déplie les détails techniques réels du constat', () => {
    const { container } = render(<IssueCard issue={reviewFixture.issues[0]} />);
    expect(container.querySelector('#issue-details-security-sec-1')).toBeNull();

    const toggle = screen.getByRole('button', { name: 'Voir les détails' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Masquer les détails' })).toBeInTheDocument();
    const details = container.querySelector('#issue-details-security-sec-1');
    expect(details).not.toBeNull();
    expect(within(details).getByText('Agent responsable')).toBeInTheDocument();
    expect(within(details).getByText('SEC-1')).toBeInTheDocument();
    expect(within(details).getByText('SQL injection detected')).toBeInTheDocument();
    expect(details.textContent).toContain('cursor.execute');
  });

  it('conserve la recommandation originale lorsqu’elle diffère de la traduction', () => {
    const issue = {
      ...reviewFixture.issues[1],
      recommendation: 'Split this function into smaller units.',
      recommendation_is_original: false,
      recommendation_original: 'Découpez la fonction en sous-fonctions plus simples.',
      translation_note: 'Texte original de l’agent (non traduit).',
    };
    render(<IssueCard issue={issue} />);
    expect(screen.getByText('Split this function into smaller units.')).toBeInTheDocument();
    expect(screen.getByText('Texte original de l’agent (non traduit).')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Voir les détails' }));
    expect(screen.getByText('Recommandation originale de l’agent')).toBeInTheDocument();
    expect(
      screen.getAllByText('Découpez la fonction en sous-fonctions plus simples.').length,
    ).toBeGreaterThanOrEqual(1);
  });
});

describe('ReportSection et TechnicalDetails', () => {
  const securitySection = {
    ...reviewFixture.reports.find((report) => report.key === 'security'),
    findings: [reviewFixture.issues[0]],
  };
  const synthesisSection = reviewFixture.reports.find((report) => report.key === 'synthesis');
  const globalSection = reviewFixture.reports.find((report) => report.key === 'global');

  it('affiche un rapport disponible avec ses liens PDF, JSON et ses constats', () => {
    const { container } = renderWithRouter(
      <ReportSection
        section={securitySection}
        index={1}
        total={5}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );

    expect(screen.getByText('Sécurité')).toBeInTheDocument();
    expect(screen.getByText('Rapport 2 sur 5')).toBeInTheDocument();
    expect(screen.getByText('1 problème critique de sécurité a été détecté.')).toBeInTheDocument();
    expect(screen.getByText('src/app.py')).toBeInTheDocument();
    expect(screen.getByText('Utilisez des requêtes paramétrées.')).toBeInTheDocument();
    expect(screen.getByText(/Périmètre des comptages : Constats de ce rapport/)).toBeInTheDocument();
    expect(container.querySelector('[data-counts-scope="report_findings"]')).not.toBeNull();
    expect(screen.getByText('Couverture et limites de l’analyse')).toBeInTheDocument();
    expect(screen.getByText('Fichiers analysés')).toBeInTheDocument();

    const pdfLink = screen.getByRole('link', { name: 'Télécharger ce rapport en PDF' });
    expect(pdfLink).toHaveAttribute(
      'href',
      `/api/reviews/${reviewFixture.id}/reports/security/pdf?lang=fr`,
    );
    const openLink = screen.getByRole('link', { name: 'Ouvrir dans un nouvel onglet' });
    expect(openLink).toHaveAttribute(
      'href',
      `/api/reviews/${reviewFixture.id}/reports/security/pdf?lang=fr&inline=1`,
    );
    const jsonLink = screen.getByRole('link', { name: 'Télécharger le JSON' });
    expect(jsonLink).toHaveAttribute(
      'href',
      `/api/reviews/${reviewFixture.id}/download?type=security`,
    );

    expect(container.querySelector('[data-issue-id="sec-1"]')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Afficher les constats de ce rapport' }));
    expect(container.querySelector('[data-issue-id="sec-1"]')).not.toBeNull();
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Masquer les constats de ce rapport' })).toBeInTheDocument();
  });

  it('déplie les détails techniques avec commits, extraits et métriques réelles', () => {
    const { container } = renderWithRouter(
      <ReportSection
        section={securitySection}
        index={1}
        total={5}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );

    const technicalButton = screen.getByRole('button', { name: 'Détails techniques' });
    expect(technicalButton).toHaveAttribute('aria-expanded', 'false');
    expect(container.textContent).not.toContain('def456');

    fireEvent.click(technicalButton);
    expect(technicalButton).toHaveAttribute('aria-expanded', 'true');
    expect(container.textContent).toContain('abc123');
    expect(container.textContent).toContain('def456');
    expect(screen.getByText('security')).toBeInTheDocument();
    expect(screen.getAllByText('Analyse statique uniquement.').length).toBeGreaterThanOrEqual(1);
    expect(container.textContent).toContain('cursor.execute("SELECT * FROM users")');
    expect(container.textContent).toContain('"total_findings": 1');

    fireEvent.click(screen.getByRole('button', { name: /Afficher le JSON/ }));
    expect(container.textContent).toContain('"agent": "security"');
    expect(screen.getByRole('button', { name: /Masquer le JSON/ })).toBeInTheDocument();
  });

  it('présente la synthèse finale sans inventer de points forts', () => {
    renderWithRouter(
      <ReportSection
        section={synthesisSection}
        index={4}
        total={5}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );
    expect(screen.getByText('Rapport 5 sur 5')).toBeInTheDocument();
    expect(screen.getByText('Synthèse finale')).toBeInTheDocument();
    expect(screen.getByText(/Décision de la synthèse : Modifications requises/)).toBeInTheDocument();
    expect(screen.getByText(/Niveau de risque : Élevé/)).toBeInTheDocument();
    expect(screen.getByText('Injection SQL exploitable.')).toBeInTheDocument();
    expect(screen.getByText('Bonne séparation des modules.')).toBeInTheDocument();
    expect(screen.getByText('Corrigez les problèmes critiques.')).toBeInTheDocument();
    expect(screen.getByText('Ajoutez des tests.')).toBeInTheDocument();
    expect(screen.queryByText('Aucune donnée disponible')).not.toBeInTheDocument();
    expect(screen.getByText(/Périmètre des comptages : Constats corrélés/)).toBeInTheDocument();
    expect(
      screen.getByText(/Rappel du total global : 3 actif\(s\) · 1 corrigé\(s\) · 1 préexistant\(s\)/),
    ).toBeInTheDocument();
    expect(document.querySelector('[data-global-counts="true"]')).not.toBeNull();
  });

  it('affiche le rapport global dérivé avec couverture, distributions et comptages de toute l’analyse', () => {
    const { container } = renderWithRouter(
      <ReportSection
        section={globalSection}
        index={0}
        total={5}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );
    expect(screen.getByText('Rapport 1 sur 5')).toBeInTheDocument();
    expect(screen.getByText('Rapport global')).toBeInTheDocument();
    expect(
      screen.getByText('Rapport dérivé en lecture seule, calculé à partir des rapports persistés.'),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Périmètre des comptages : Tous les constats de l’analyse/),
    ).toBeInTheDocument();
    expect(container.querySelector('[data-counts-scope="all_findings"]')).not.toBeNull();
    expect(screen.getByText('Couverture et limites de l’analyse')).toBeInTheDocument();
    expect(screen.getAllByText('Analyse statique uniquement.').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('Agent Sécurité')).toBeInTheDocument();
    expect(screen.getByText('Agent Dette technique')).toBeInTheDocument();
    expect(screen.getByText('Agent Dépendances')).toBeInTheDocument();
    expect(screen.getByText('Agent Synthèse')).toBeInTheDocument();
  });

  it('distingue une couverture absente d’une valeur nulle ou vide', () => {
    const { container } = render(
      <CoverageBlock
        coverage={{
          agents: [
            {
              report_key: 'dependency',
              agent: 'dependency',
              agent_label_key: 'agent.dependency',
              status: 'available',
              available: true,
              files_analyzed: 0,
              languages_analyzed: [],
              unsupported_languages: null,
              available_fields: ['files_analyzed', 'languages_analyzed'],
              limitations: [],
            },
          ],
        }}
      />,
    );
    const agent = container.querySelector('[data-coverage-agent="dependency"]');
    expect(agent.textContent).toContain('Fichiers analysés');
    expect(agent.textContent).toContain('0');
    expect(agent.textContent).toContain('Langages analysés');
    expect(agent.textContent).toContain('Aucun');
    expect(agent.textContent).toContain('Langages non pris en charge');
    expect(agent.textContent).toContain('Non disponible');
    expect(agent.textContent).not.toContain('NaN');
  });

  it('signale un rapport indisponible ou en erreur sans produire de lien PDF', () => {
    const { rerender } = renderWithRouter(
      <ReportSection
        section={{ ...reviewFixture.reports[2], status: 'unavailable', title: 'Dépendances' }}
        index={2}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );
    expect(screen.getByText('Ce rapport n’est pas disponible pour cette analyse.')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Télécharger ce rapport en PDF' })).not.toBeInTheDocument();

    rerender(
      <ReportSection
        section={{ ...reviewFixture.reports[2], status: 'error', title: 'Dépendances' }}
        index={2}
        reviewId={reviewFixture.id}
        language="fr"
      />,
    );
    expect(screen.getByText('Le rapport existe mais n’a pas pu être lu ou exploité.')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Télécharger ce rapport en PDF' })).not.toBeInTheDocument();
  });

  it('ne rend rien dans TechnicalDetails si les détails techniques sont indisponibles', () => {
    const { container } = render(
      <TechnicalDetails
        technical={{ available: false }}
        reviewId={reviewFixture.id}
        reportType="security"
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
