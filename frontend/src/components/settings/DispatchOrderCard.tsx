import { useTranslation } from 'react-i18next';
import { ChevronDown, ListOrdered } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../Card';
import type { ModelDispatchOrder } from '../../api/types_slicer';

const ORDERS: { value: ModelDispatchOrder; key: string; fallback: string }[] = [
  { value: 'fewest_hours', key: 'settings.dispatchOrderFewestHours', fallback: 'with the fewest print hours (default)' },
  { value: 'most_hours', key: 'settings.dispatchOrderMostHours', fallback: 'with the most print hours' },
  { value: 'least_recently_used', key: 'settings.dispatchOrderLeastRecentlyUsed', fallback: 'idle the longest' },
  { value: 'priority', key: 'settings.dispatchOrderPriority', fallback: "by each printer's priority" },
];

export function DispatchOrderCard({
  value,
  onChange,
}: {
  value: ModelDispatchOrder | undefined;
  onChange: (value: ModelDispatchOrder) => void;
}) {
  const { t } = useTranslation();
  return (
    <Card id="card-dispatch-order">
      <CardHeader>
        <h3 className="text-base font-semibold text-white flex items-center gap-2">
          <ListOrdered className="w-4 h-4 text-bambu-green" />
          {t('settings.dispatchOrderTitle', 'Printer order for any-model jobs')}
        </h3>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-bambu-gray">
          {t('settings.dispatchOrderDescription', 'When a job is queued for any printer of a model, this decides which of the printers that could run it gets it. A printer that is busy, offline or short of filament is passed over whatever the order.')}
        </p>
        <div className="w-full sm:w-1/2">
          <label htmlFor="model_dispatch_order" className="block text-xs text-bambu-gray mb-1">
            {t('settings.dispatchOrderLabel', 'Pick the printer')}
          </label>
          <div className="relative">
            <select
              id="model_dispatch_order"
              value={value ?? 'fewest_hours'}
              onChange={(e) => onChange(e.target.value as ModelDispatchOrder)}
              className="w-full px-3 py-2 pr-10 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-white text-sm focus:border-bambu-green focus:outline-none appearance-none cursor-pointer"
            >
              {ORDERS.map((order) => (
                <option key={order.value} value={order.value}>
                  {t(order.key, order.fallback)}
                </option>
              ))}
            </select>
            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-bambu-gray pointer-events-none" />
          </div>
          <p className="text-xs text-bambu-gray mt-1">
            {t('settings.dispatchOrderHelp', "Fewest hours spreads the wear across the farm. Most hours uses up the machines due for replacement first. Idle the longest goes by each printer's last finished print; one that never printed goes first. By priority follows the Priority field in each printer's settings: lowest number first, printers without one last.")}
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
