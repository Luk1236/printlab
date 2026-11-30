import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  ChevronDown,
  ChevronRight,
  Download,
  Minus,
  PackageCheck,
  Plus,
  ShoppingBag,
  Truck,
} from 'lucide-react';
import { request, API_BASE, getAuthToken } from '../api/core';
import { Button } from './Button';
import { Card, CardContent } from './Card';
import { useToast } from '../contexts/ToastContext';

interface FinishedGoodItem {
  sku: string;
  name: string;
  quantity_on_hand: number;
  min_stock: number;
  bin_location: string;
  library_file_id: number | null;
  archive_id: number | null;
  filament_material: string;
}

interface EcommerceOrder {
  order_id: string;
  source: string;
  order_reference: string;
  order_status: 'ready_to_ship' | 'printing' | 'needs_mapping' | 'shipped';
  customer: { name?: string; email?: string };
  total_parts_quantity: number;
  fulfillment_plan?: {
    total_from_stock: number;
    total_to_print: number;
    fully_in_stock: boolean;
  };
  queued_item_ids?: number[];
  unmapped_skus?: Array<{ sku: string; quantity: number }>;
  tracking?: { carrier?: string; tracking_number?: string } | null;
}

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  ready_to_ship: { label: 'Versandbereit', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' },
  printing: { label: 'Im Druck (Queue)', cls: 'bg-sky-500/20 text-sky-300 border-sky-500/30' },
  needs_mapping: { label: 'SKU zuordnen', cls: 'bg-amber-500/20 text-amber-300 border-amber-500/30' },
  shipped: { label: 'Versendet', cls: 'bg-bambu-dark-tertiary text-bambu-gray-light border-bambu-dark-tertiary' },
};

export function EcommerceFulfillmentPanel() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [expanded, setExpanded] = useState(false);
  const [tab, setTab] = useState<'orders' | 'stock'>('orders');
  const [trackingByOrder, setTrackingByOrder] = useState<Record<string, string>>({});

  // Neues Fertigwaren-SKU Formular
  const [newSku, setNewSku] = useState('');
  const [newName, setNewName] = useState('');
  const [newQty, setNewQty] = useState(0);
  const [newLibId, setNewLibId] = useState('');

  const ordersQuery = useQuery<{ orders: EcommerceOrder[]; count: number }>({
    queryKey: ['ecommerce-orders'],
    queryFn: () => request('/integrations/ecommerce/orders'),
    enabled: expanded,
    staleTime: 10000,
  });

  const stockQuery = useQuery<{ items: FinishedGoodItem[]; count: number }>({
    queryKey: ['finished-goods'],
    queryFn: () => request('/finished-goods'),
    enabled: expanded,
    staleTime: 10000,
  });

  const shipMutation = useMutation({
    mutationFn: ({ orderId, tracking }: { orderId: string; tracking: string }) =>
      request(`/integrations/ecommerce/orders/${encodeURIComponent(orderId)}/ship`, {
        method: 'POST',
        body: JSON.stringify({ tracking_number: tracking, carrier: 'DHL' }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Als versendet markiert' : 'Marked as shipped', 'success');
      queryClient.invalidateQueries({ queryKey: ['ecommerce-orders'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Versand-Update fehlgeschlagen', 'error');
    },
  });

  const adjustStockMutation = useMutation({
    mutationFn: ({ sku, delta }: { sku: string; delta: number }) =>
      request(`/finished-goods/${encodeURIComponent(sku)}/adjust`, {
        method: 'POST',
        body: JSON.stringify({ delta, reason: 'UI-Korrektur' }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['finished-goods'] }),
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Bestandsänderung fehlgeschlagen', 'error');
    },
  });

  const addSkuMutation = useMutation({
    mutationFn: () =>
      request('/finished-goods', {
        method: 'POST',
        body: JSON.stringify({
          sku: newSku,
          name: newName || newSku,
          quantity_on_hand: newQty,
          min_stock: 1,
          library_file_id: newLibId ? Number(newLibId) : null,
        }),
      }),
    onSuccess: () => {
      showToast('SKU gespeichert', 'success');
      setNewSku('');
      setNewName('');
      setNewQty(0);
      setNewLibId('');
      queryClient.invalidateQueries({ queryKey: ['finished-goods'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'SKU konnte nicht gespeichert werden', 'error');
    },
  });

  const downloadDhlCsv = async () => {
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch(`${API_BASE}/integrations/ecommerce/orders/shipping-labels/csv`, {
        method: 'POST',
        credentials: 'include',
        headers,
        body: JSON.stringify({ order_ids: null }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'dhl_versandlabels_offen.csv';
      a.click();
      URL.revokeObjectURL(url);
      showToast('DHL-CSV heruntergeladen', 'success');
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : 'CSV-Download fehlgeschlagen', 'error');
    }
  };

  return (
    <Card className="mb-4">
      <div className="p-3 sm:p-4">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="w-full flex items-center justify-between text-left"
        >
          <div className="flex items-center gap-2">
            {expanded ? <ChevronDown className="w-4 h-4 text-bambu-gray" /> : <ChevronRight className="w-4 h-4 text-bambu-gray" />}
            <ShoppingBag className="w-4 h-4 text-bambu-green" />
            <span className="text-sm font-semibold text-white">
              {isDe
                ? 'Shop-Aufträge & Fertigwarenlager (Etsy / Shopify / DHL End-to-End)'
                : 'Shop Orders & Finished Goods (Etsy / Shopify / DHL End-to-End)'}
            </span>
          </div>
          <span className="text-xs text-bambu-gray">
            {expanded ? (isDe ? 'Einklappen' : 'Collapse') : (isDe ? 'Aufklappen' : 'Expand')}
          </span>
        </button>

        {expanded && (
          <CardContent className="px-0 pb-0 pt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-bambu-dark-tertiary pb-2">
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant={tab === 'orders' ? 'primary' : 'secondary'}
                  onClick={() => setTab('orders')}
                >
                  <Truck className="w-3.5 h-3.5" />
                  Bestellungen ({ordersQuery.data?.count ?? 0})
                </Button>
                <Button
                  size="sm"
                  variant={tab === 'stock' ? 'primary' : 'secondary'}
                  onClick={() => setTab('stock')}
                >
                  <PackageCheck className="w-3.5 h-3.5" />
                  Fertigwarenlager ({stockQuery.data?.count ?? 0})
                </Button>
              </div>
              {tab === 'orders' && (
                <Button size="sm" variant="secondary" onClick={downloadDhlCsv}>
                  <Download className="w-3.5 h-3.5" />
                  DHL-Labels CSV
                </Button>
              )}
            </div>

            {tab === 'orders' ? (
              <div className="space-y-2">
                {(ordersQuery.data?.orders ?? []).length === 0 ? (
                  <p className="text-xs text-bambu-gray py-2">
                    Noch keine Shop-Bestellungen eingegangen (Shopify / Etsy / WooCommerce Webhooks füllen diese Liste automatisch).
                  </p>
                ) : (
                  (ordersQuery.data?.orders ?? []).map((order) => {
                    const badge = STATUS_BADGE[order.order_status] ?? STATUS_BADGE.printing;
                    const trackingInput = trackingByOrder[order.order_id] ?? '';
                    return (
                      <div
                        key={order.order_id}
                        className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary text-xs"
                      >
                        <div className="space-y-0.5 min-w-[200px]">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-white">{order.order_reference}</span>
                            <span className={`px-2 py-0.5 rounded border text-[11px] ${badge.cls}`}>
                              {badge.label}
                            </span>
                          </div>
                          <p className="text-bambu-gray">
                            {order.customer?.name || 'Kunde'} · Lager: {order.fulfillment_plan?.total_from_stock ?? 0}× · Nachdruck:{' '}
                            {order.fulfillment_plan?.total_to_print ?? 0}×
                            {(order.queued_item_ids?.length ?? 0) > 0 && ` (${order.queued_item_ids?.length} Queue-Jobs)`}
                          </p>
                        </div>

                        {order.order_status !== 'shipped' ? (
                          <div className="flex items-center gap-2">
                            <input
                              type="text"
                              value={trackingInput}
                              onChange={(e) => setTrackingByOrder((p) => ({ ...p, [order.order_id]: e.target.value }))}
                              placeholder="DHL-Sendungsnr."
                              className="w-36 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary px-2 py-1 text-white"
                            />
                            <Button
                              size="sm"
                              disabled={!trackingInput.trim() || shipMutation.isPending}
                              onClick={() => shipMutation.mutate({ orderId: order.order_id, tracking: trackingInput })}
                            >
                              Versendet
                            </Button>
                          </div>
                        ) : (
                          <span className="text-emerald-400 font-medium">
                            {order.tracking?.carrier}: {order.tracking?.tracking_number}
                          </span>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            ) : (
              <div className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
                  <input
                    type="text"
                    placeholder="SKU (z. B. CLIP-01)"
                    value={newSku}
                    onChange={(e) => setNewSku(e.target.value)}
                    className="rounded bg-bambu-dark border border-bambu-dark-tertiary px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="text"
                    placeholder="Produktname"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    className="rounded bg-bambu-dark border border-bambu-dark-tertiary px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="number"
                    min={0}
                    placeholder="Bestand"
                    value={newQty}
                    onChange={(e) => setNewQty(Number(e.target.value) || 0)}
                    className="rounded bg-bambu-dark border border-bambu-dark-tertiary px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="number"
                    min={1}
                    placeholder="Bibliothek-ID (Auto-Druck)"
                    value={newLibId}
                    onChange={(e) => setNewLibId(e.target.value)}
                    className="rounded bg-bambu-dark border border-bambu-dark-tertiary px-2.5 py-1.5 text-white"
                  />
                  <Button
                    size="sm"
                    disabled={!newSku.trim() || addSkuMutation.isPending}
                    onClick={() => addSkuMutation.mutate()}
                  >
                    SKU anlegen
                  </Button>
                </div>

                <div className="space-y-1.5">
                  {(stockQuery.data?.items ?? []).map((item) => (
                    <div
                      key={item.sku}
                      className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary text-xs"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-white">{item.sku}</span>
                        <span className="text-bambu-gray ml-2">{item.name}</span>
                        {item.library_file_id && (
                          <span className="text-bambu-green ml-2">· Auto-Druck Datei #{item.library_file_id}</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={item.quantity_on_hand <= 0 || adjustStockMutation.isPending}
                          onClick={() => adjustStockMutation.mutate({ sku: item.sku, delta: -1 })}
                        >
                          <Minus className="w-3 h-3" />
                        </Button>
                        <span className="w-8 text-center font-semibold text-white tabular-nums">
                          {item.quantity_on_hand}
                        </span>
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={adjustStockMutation.isPending}
                          onClick={() => adjustStockMutation.mutate({ sku: item.sku, delta: 1 })}
                        >
                          <Plus className="w-3 h-3" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        )}
      </div>
    </Card>
  );
}
