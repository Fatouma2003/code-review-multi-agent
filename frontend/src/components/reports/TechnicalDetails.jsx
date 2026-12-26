import { useState } from 'react';
import { Braces, ChevronDown, Download, FileJson2, GitCommitHorizontal, Info } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { jsonDownloadUrl } from '../../services/api';

function JsonBlock({ value }) {
  return (
    <pre
      className="tech overflow-x-auto whitespace-pre rounded-xl bg-slate-900 p-3.5 text-xs leading-relaxed text-slate-100"
      dir="ltr"
    >
      {value}
    </pre>
  );
}

function CommitValue({ label, value }) {
  if (!value) return null;
  return (
    <div>
      <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="tech mt-1 break-all text-xs text-slate-700" dir="ltr">
        {value}
      </dd>
    </div>
  );
}

export default function TechnicalDetails({ technical, reviewId, reportType, codeExcerpts = [] }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [rawOpen, setRawOpen] = useState(false);

  if (!technical || technical.available === false) return null;

  const metrics = technical.metrics && Object.keys(technical.metrics).length > 0
    ? technical.metrics
    : null;
  const metadata = technical.metadata && Object.keys(technical.metadata).length > 0
    ? technical.metadata
    : null;
  const raw = technical.raw;
  const limitations = Array.isArray(technical.limitations) ? technical.limitations : [];
  const agentIds = Array.isArray(technical.agent_ids) ? technical.agent_ids : [];

  return (
    <div className="mt-5 border-t border-slate-100 pt-4">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="btn-secondary !px-3 !py-2 text-xs"
      >
        <Braces className="h-4 w-4" aria-hidden="true" />
        {t('reports.technicalDetails')}
        <ChevronDown
          className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {open ? (
        <div className="fade-in mt-4 space-y-4 rounded-2xl bg-slate-50 p-4">
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <CommitValue label={t('reports.baseCommit')} value={technical.base_commit} />
            <CommitValue label={t('reports.headCommit')} value={technical.head_commit} />
            {typeof technical.changed_files_count === 'number' ? (
              <div>
                <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                  {t('reports.changedFiles')}
                </dt>
                <dd className="mt-1 text-sm font-semibold tabular-nums text-slate-700">
                  {technical.changed_files_count}
                </dd>
              </div>
            ) : null}
          </dl>

          {agentIds.length > 0 ? (
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                {t('reports.agentIds')}
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {agentIds.map((agentId) => (
                  <span
                    key={agentId}
                    className="tech rounded-lg bg-white px-2 py-1 text-xs text-slate-700 ring-1 ring-slate-200"
                    dir="ltr"
                  >
                    {agentId}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          {limitations.length > 0 ? (
            <div>
              <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-400">
                <Info className="h-3.5 w-3.5" aria-hidden="true" />
                {t('reports.limitations')}
              </p>
              <ul className="mt-1.5 list-disc space-y-1 ps-5 text-xs leading-relaxed text-slate-600">
                {limitations.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {Array.isArray(codeExcerpts) && codeExcerpts.length > 0 ? (
            <div>
              <p className="mb-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-400">
                {t('reports.codeExcerpts')}
              </p>
              <div className="space-y-2">
                {codeExcerpts.map((excerpt, index) => (
                  <div key={index} className="rounded-xl border border-slate-200 bg-white p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-700">{excerpt.title}</span>
                      <span className="tech text-[11px] text-slate-500" dir="ltr">
                        {excerpt.file}
                        {excerpt.line ? `:${excerpt.line}` : ''}
                        {excerpt.end_line && excerpt.end_line !== excerpt.line
                          ? `-${excerpt.end_line}`
                          : ''}
                      </span>
                    </div>
                    <pre
                      className="tech mt-2 overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-slate-900 p-2.5 text-xs text-slate-100"
                      dir="ltr"
                    >
                      {excerpt.text}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {metrics ? (
            <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-400">
                <GitCommitHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                {t('reports.metrics')}
              </p>
              <JsonBlock value={JSON.stringify(metrics, null, 2)} />
            </div>
          ) : null}

          {metadata ? (
            <div>
              <p className="mb-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-400">
                {t('reports.metadataLabel')}
              </p>
              <JsonBlock value={JSON.stringify(metadata, null, 2)} />
            </div>
          ) : null}

          {raw ? (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setRawOpen((value) => !value)}
                  aria-expanded={rawOpen}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary-700 hover:text-primary-800"
                >
                  <FileJson2 className="h-4 w-4" aria-hidden="true" />
                  {rawOpen ? t('common.hideRaw') : t('common.showRaw')}
                  <span className="font-normal text-slate-500">· {t('reports.rawJson')}</span>
                </button>
                <a
                  href={jsonDownloadUrl(reviewId, reportType)}
                  className="btn-secondary !px-2.5 !py-1.5 text-xs"
                  download
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('reports.downloadJson')}
                </a>
              </div>
              {rawOpen ? (
                <div className="mt-2">
                  <JsonBlock
                    value={typeof raw === 'string' ? raw : JSON.stringify(raw, null, 2)}
                  />
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
