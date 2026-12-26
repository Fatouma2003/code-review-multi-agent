import { AlertTriangle, BarChart3, FileSearch, Info } from 'lucide-react';
import { useTranslation } from 'react-i18next';

const COVERAGE_FIELDS = [
  'files_analyzed',
  'languages_analyzed',
  'unsupported_languages',
  'parse_errors',
  'analysis_errors',
  'warnings',
  'skipped_files',
];

function formatValue(value, t) {
  if (value === null || value === undefined) return t('coverage.unavailable');
  if (Array.isArray(value)) {
    return value.length > 0 ? value.join(', ') : t('coverage.none');
  }
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

function AgentCoverage({ agent }) {
  const { t } = useTranslation();
  const availableFields = Array.isArray(agent.available_fields) ? agent.available_fields : [];
  const agentKey = agent.agent || 'unknown';
  const agentLabel = t(agent.agent_label_key || `agent.${agentKey}`, {
    defaultValue: t('agent.unknown'),
  });
  const limitations = Array.isArray(agent.limitations) ? agent.limitations : [];

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3.5" data-coverage-agent={agent.report_key || agentKey}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-bold text-slate-900">{agentLabel}</h4>
        <div className="flex flex-wrap items-center gap-1.5">
          {agent.degraded ? (
            <span className="chip bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200">
              {t('coverage.degraded')}
            </span>
          ) : null}
          {agent.status && agent.status !== 'available' ? (
            <span className="chip bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">
              {t(`report.status.${agent.status}`, { defaultValue: agent.status })}
            </span>
          ) : null}
        </div>
      </div>
      {agent.available === false ? (
        <p className="mt-2 text-xs text-slate-500">{t('coverage.unavailable')}</p>
      ) : (
        <dl className="mt-2.5 grid gap-2 sm:grid-cols-2">
          {COVERAGE_FIELDS.map((field) => {
            const present = availableFields.includes(field);
            const value = present ? agent[field] : null;
            return (
              <div key={field} className="min-w-0">
                <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                  {t(`coverage.${field}`)}
                </dt>
                <dd
                  className={`mt-0.5 break-words text-xs ${
                    present ? 'text-slate-700' : 'italic text-slate-400'
                  }`}
                >
                  {formatValue(value, t)}
                </dd>
              </div>
            );
          })}
        </dl>
      )}
      {limitations.length > 0 ? (
        <div className="mt-3 border-t border-slate-100 pt-2.5">
          <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
            {t('coverage.limitations')}
          </p>
          <ul className="mt-1 list-disc space-y-1 ps-5 text-xs leading-relaxed text-slate-600">
            {limitations.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export default function CoverageBlock({ coverage, showHeading = true }) {
  const { t } = useTranslation();
  if (!coverage) return null;

  const agents = Array.isArray(coverage.agents) ? coverage.agents : [coverage];
  const review = coverage.review || null;
  const limitations = Array.isArray(coverage.limitations) ? coverage.limitations : [];
  const agentsExecuted = Array.isArray(review?.agents_executed) ? review.agents_executed : [];
  const degradedAgents = Array.isArray(review?.degraded_agents) ? review.degraded_agents : [];

  return (
    <section className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4" aria-label={t('coverage.title')}>
      {showHeading ? (
        <div className="mb-3 flex items-start gap-2.5">
          <BarChart3 className="mt-0.5 h-4 w-4 shrink-0 text-primary-600" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-bold text-slate-900">{t('coverage.title')}</h3>
            <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{t('coverage.subtitle')}</p>
          </div>
        </div>
      ) : null}

      {coverage.available === false ? (
        <p className="flex items-center gap-1.5 rounded-xl bg-white px-3 py-2 text-xs text-slate-500 ring-1 ring-inset ring-slate-200">
          <Info className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {t('coverage.unavailable')}
        </p>
      ) : (
        <>
          <div className={agents.length > 1 ? 'grid gap-3 lg:grid-cols-2' : 'space-y-3'}>
            {agents.map((agent) => (
              <AgentCoverage key={agent.report_key || agent.agent || 'agent'} agent={agent} />
            ))}
          </div>

          {review?.available ? (
            <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3.5">
              <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500">
                <FileSearch className="h-3.5 w-3.5" aria-hidden="true" />
                {t('coverage.reviewMetadata')}
              </h4>
              <dl className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
                {review.status ? (
                  <div>
                    <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                      {t('coverage.status')}
                    </dt>
                    <dd className="mt-0.5 text-slate-700">{review.status}</dd>
                  </div>
                ) : null}
                {review.generated_at ? (
                  <div>
                    <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                      {t('coverage.generatedAt')}
                    </dt>
                    <dd className="mt-0.5 text-slate-700">{review.generated_at}</dd>
                  </div>
                ) : null}
                {agentsExecuted.length > 0 ? (
                  <div>
                    <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                      {t('coverage.agentsExecuted')}
                    </dt>
                    <dd className="mt-0.5 break-words text-slate-700">{agentsExecuted.join(', ')}</dd>
                  </div>
                ) : null}
                {degradedAgents.length > 0 ? (
                  <div>
                    <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                      {t('coverage.degraded')}
                    </dt>
                    <dd className="mt-0.5 flex flex-wrap items-center gap-1 text-amber-800">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      {degradedAgents.join(', ')}
                    </dd>
                  </div>
                ) : null}
              </dl>
            </div>
          ) : null}

          {limitations.length > 0 ? (
            <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5">
              <h4 className="text-xs font-bold uppercase tracking-wide text-amber-900">
                {t('coverage.limitations')}
              </h4>
              <ul className="mt-1.5 list-disc space-y-1 ps-5 text-xs leading-relaxed text-amber-950">
                {limitations.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
