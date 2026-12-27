import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Lightbulb, Loader2 } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api/client';

interface WasteBalanceStatsProps {
  currency: string;
  dateFrom?: string;
  dateTo?: string;
  createdById?: number;
}

function formatGrams(grams: number): string {
  return grams >= 1000 ? `${(grams / 1000).toFixed(2)} kg` : `${grams.toFixed(grams < 10 ? 1 : 0)} g`;
}

function monthLabel(month: string): string {
  const [year, number] = month.split('-').map(Number);
  return new Date(year, number - 1, 1).toLocaleDateString(undefined, { month: 'short', year: '2-digit' });
}

/** Zwei Farbfelder für den Farbwechsel mit dem meisten Abfall. */
function ColorChange({ change }: { change: string }) {
  return (
    <span className="inline-flex items-center gap-1 align-middle">
      {change.split('>').map((color, index) => (
        <span key={index} className="inline-flex items-center gap-1">
          {index > 0 && <span aria-hidden="true">→</span>}
          <span className="inline-block w-3 h-3 rounded-full border border-bambu-gray" style={{ backgroundColor: color }} title={color} />
        </span>
      ))}
    </span>
  );
}

/** Was beim Farbwechsel im Müll landet: gesamt, je Monat und die Drucke mit dem meisten Abfall. */
export function WasteBalanceStats({ currency, dateFrom, dateTo, createdById }: WasteBalanceStatsProps) {
  const { t } = useTranslation();
  const { data, isLoading, isError } = useQuery({
    queryKey: ['waste-balance', dateFrom ?? null, dateTo ?? null, createdById ?? 'all'],
    queryFn: () => api.getWasteBalance({ dateFrom, dateTo, createdById }),
  });

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-8">
        <Loader2 className="w-6 h-6 text-bambu-green animate-spin" />
      </div>
    );
  }
  if (isError || !data) {
    return (
      <p className="flex items-center gap-2 text-sm text-red-700 dark:text-red-400 py-4">
        <AlertTriangle className="w-4 h-4" />
        {t('stats.waste.loadFailed')}
      </p>
    );
  }

  const measuring = data.measuring && <p className="text-xs text-bambu-gray">{t('stats.waste.measuring')}</p>;
  if (data.prints === 0) {
    return (
      <div className="py-4 space-y-2">
        {measuring || <p className="text-sm text-bambu-gray">{t('stats.waste.empty')}</p>}
      </div>
    );
  }

  const tiles = [
    { label: t('stats.waste.total'), value: formatGrams(data.total_grams) },
    { label: t('stats.waste.cost'), value: `${currency} ${data.total_cost.toFixed(2)}` },
    { label: t('stats.waste.share'), value: `${data.share_percent} %` },
  ];
  const months = data.months.map((month) => ({ ...month, label: monthLabel(month.month) }));
  const order = data.top.filter((print) => print.order_saving_grams > 0);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-3">
        {tiles.map((tile) => (
          <div key={tile.label}>
            <p className="text-xs text-bambu-gray">{tile.label}</p>
            <p className="text-xl font-semibold text-white">{tile.value}</p>
          </div>
        ))}
      </div>
      {measuring}

      {months.length > 1 && (
        <div>
          <p className="text-xs text-bambu-gray mb-1">{t('stats.waste.perMonth')}</p>
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={months}>
              <CartesianGrid strokeDasharray="3 3" stroke="#3d3d3d" vertical={false} />
              <XAxis dataKey="label" stroke="#9ca3af" tick={{ fontSize: 11 }} />
              <YAxis stroke="#9ca3af" tick={{ fontSize: 11 }} width={48} tickFormatter={formatGrams} />
              <Tooltip
                cursor={{ fill: 'rgba(156, 163, 175, 0.15)' }}
                contentStyle={{ backgroundColor: '#2d2d2d', border: '1px solid #3d3d3d', borderRadius: '8px', color: '#ffffff' }}
                formatter={(value, _name, item) => [
                  `${formatGrams(Number(value))} · ${currency} ${item.payload.cost.toFixed(2)}`,
                  t('stats.waste.total'),
                ]}
              />
              <Bar dataKey="grams" fill="#00ae42" radius={[4, 4, 0, 0]} maxBarSize={40} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-bambu-gray border-b border-bambu-dark-tertiary">
              <th className="py-2 pr-4 font-medium">{t('stats.waste.top')}</th>
              <th className="py-2 pr-4 font-medium text-right">{t('stats.waste.changes')}</th>
              <th className="py-2 pr-4 font-medium">{t('stats.waste.worst')}</th>
              <th className="py-2 pr-4 font-medium text-right">{t('stats.waste.total')}</th>
              <th className="py-2 font-medium text-right">{t('stats.waste.cost')}</th>
            </tr>
          </thead>
          <tbody>
            {data.top.map((print, index) => (
              <tr key={index} className="border-b border-bambu-dark-tertiary/50 last:border-b-0">
                <td className="py-2 pr-4 text-white max-w-48 truncate" title={print.name}>
                  {print.name}
                </td>
                <td className="py-2 pr-4 text-bambu-gray text-right">{print.changes}</td>
                <td className="py-2 pr-4 text-bambu-gray whitespace-nowrap">
                  {print.worst_change && (
                    <>
                      <ColorChange change={print.worst_change} /> {formatGrams(print.worst_change_grams)}
                    </>
                  )}
                </td>
                <td className="py-2 pr-4 text-bambu-gray text-right whitespace-nowrap">
                  {formatGrams(print.grams)}
                  {print.share_percent !== null && ` (${print.share_percent} %)`}
                </td>
                <td className="py-2 text-bambu-gray text-right whitespace-nowrap">
                  {currency} {print.cost.toFixed(2)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="space-y-1 text-sm text-bambu-gray">
        {order.map((print, index) => (
          <li key={index} className="flex gap-2">
            <Lightbulb className="w-4 h-4 mt-0.5 flex-shrink-0 text-yellow-600 dark:text-yellow-400" />
            {t('stats.waste.orderHint', { name: print.name, grams: formatGrams(print.order_saving_grams) })}
          </li>
        ))}
        <li className="flex gap-2">
          <Lightbulb className="w-4 h-4 mt-0.5 flex-shrink-0 text-yellow-600 dark:text-yellow-400" />
          {t('stats.waste.copiesHint')}
        </li>
      </ul>
    </div>
  );
}
