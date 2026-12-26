import { Loader2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function LoadingState({ text }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-200 bg-white px-6 py-14 text-slate-500 shadow-soft">
      <Loader2 className="h-7 w-7 animate-spin text-primary-600" aria-hidden="true" />
      <p className="text-sm font-medium">{text || t('common.loading')}</p>
    </div>
  );
}
