import { ArrowRight, Boxes, Code2, ShieldCheck } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import StatusBadge from '../common/StatusBadge';

const ICONS = {
  security: ShieldCheck,
  quality: Code2,
  dependencies: Boxes,
};

const ICON_STYLES = {
  security: 'bg-rose-50 text-rose-600',
  quality: 'bg-primary-50 text-primary-600',
  dependencies: 'bg-sky-50 text-sky-600',
};

export default function CategoryCard({ category, reviewId }) {
  const { t } = useTranslation();
  const Icon = ICONS[category.key] || Boxes;
  const counts = category.counts || {};
  const hasIssues = (category.active_count || 0) > 0;

  return (
    <article className="card flex h-full flex-col p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div
            className={`flex h-10 w-10 items-center justify-center rounded-xl ${
              ICON_STYLES[category.key] || 'bg-slate-100 text-slate-600'
            }`}
          >
            <Icon className="h-5 w-5" aria-hidden="true" />
          </div>
          <h3 className="text-base font-bold text-slate-900">{category.label}</h3>
        </div>
        <StatusBadge status={category.state} label={category.state_label} />
      </div>

      <p className="mt-4 flex-1 text-sm leading-relaxed text-slate-600">{category.summary}</p>

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
        {hasIssues ? (
          <>
            <span className="font-semibold text-rose-700">
              {t('dashboard.critical')}: {counts.critical || 0}
            </span>
            <span className="font-semibold text-amber-700">
              {t('dashboard.important')}: {counts.important || 0}
            </span>
            <span className="font-semibold text-sky-700">
              {t('dashboard.remarks')}: {counts.remarks || 0}
            </span>
          </>
        ) : (
          <span>{category.counts?.all || 0} {t('dashboard.allFindings')}</span>
        )}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
        <Link
          to={`/issues?review=${encodeURIComponent(reviewId)}&category=${encodeURIComponent(category.issues_filter || category.key)}`}
          className="btn-primary !px-3 !py-2 text-xs"
        >
          {t('dashboard.viewIssues')}
          <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
        </Link>
        {category.report_available ? (
          <Link
            to={`/reports?review=${encodeURIComponent(reviewId)}#report-${category.report_type}`}
            className="link text-xs"
          >
            {t('dashboard.viewReports')}
          </Link>
        ) : null}
      </div>
    </article>
  );
}
