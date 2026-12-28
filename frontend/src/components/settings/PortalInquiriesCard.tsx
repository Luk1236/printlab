import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Check, Code2, Copy, Inbox } from 'lucide-react';
import { request } from '../../api/core';
import { Button } from '../Button';
import { Card, CardContent, CardHeader } from '../Card';
import { useToast } from '../../contexts/ToastContext';
import { useUiProfile } from '../../hooks/useUiProfile';
import { showsBusiness } from '../../utils/sidebarLayout';

interface PortalInquiry {
  inquiry_id: string;
  created_at: string;
  name: string;
  email: string;
  quote_id: string | null;
  notes: string;
  status: 'received' | 'contacted' | 'quoted' | 'done';
}

/** Anfragen aus dem Kundenportal; nur im Profil „Gewerbe / Vollumfang“. */
export function PortalInquiriesCard() {
  return showsBusiness(useUiProfile()) ? <InquiriesCard /> : null;
}

function InquiriesCard() {
  const { i18n } = useTranslation();
  const isDe = i18n.language.startsWith('de');
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [copied, setCopied] = useState(false);

  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://printlab.local';
  const embedSnippet = `<div id="printlab-quote-widget"></div>\n<script src="${origin}/api/v1/portal/embed.js" data-origin="${origin}"></script>`;

  const inquiriesQuery = useQuery<{ inquiries: PortalInquiry[]; count: number; trusted_frame_origins?: string[] }>({
    queryKey: ['portal-inquiries'],
    queryFn: () => request('/portal/inquiries'),
    staleTime: 10000,
  });

  const statusMutation = useMutation({
    mutationFn: ({ inquiryId, status }: { inquiryId: string; status: PortalInquiry['status'] }) =>
      request(`/portal/inquiries/${encodeURIComponent(inquiryId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => {
      showToast(isDe ? 'Anfrage-Status aktualisiert' : 'Inquiry status updated', 'success');
      queryClient.invalidateQueries({ queryKey: ['portal-inquiries'] });
    },
    onError: (err: unknown) => {
      showToast(err instanceof Error ? err.message : 'Status-Update fehlgeschlagen', 'error');
    },
  });

  const copyEmbed = async () => {
    try {
      await navigator.clipboard.writeText(embedSnippet);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      showToast(isDe ? 'Bitte Code manuell kopieren' : 'Please copy snippet manually', 'info');
    }
  };

  const rows = inquiriesQuery.data?.inquiries ?? [];
  const frameOrigins = inquiriesQuery.data?.trusted_frame_origins ?? [];

  return (
    <Card className="mt-4">
      <CardHeader>
        <h3 className="text-base font-semibold text-white flex items-center gap-2">
          <Inbox className="w-5 h-5 text-bambu-green" />
          {isDe ? 'Kundenportal-Widget & Anfragen-Postfach' : 'Customer Portal Widget & Inquiry Inbox'}
          <span className="text-xs px-2 py-0.5 rounded-full bg-white/10 text-gray-300">{rows.length}</span>
        </h3>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div>
          <div className="flex items-center justify-between gap-2 mb-1">
            <span className="text-xs text-bambu-gray flex items-center gap-1.5">
              <Code2 className="w-3.5 h-3.5" />
              {isDe ? 'HTML-Einbettungscode für Shop oder Website' : 'Embed snippet for your website'}
            </span>
            <Button size="sm" variant="secondary" onClick={() => void copyEmbed()}>
              {copied ? <Check className="w-3.5 h-3.5 mr-1" /> : <Copy className="w-3.5 h-3.5 mr-1" />}
              {copied ? (isDe ? 'Kopiert' : 'Copied') : isDe ? 'Kopieren' : 'Copy'}
            </Button>
          </div>
          <pre className="p-2.5 rounded bg-bambu-dark border border-bambu-dark-tertiary text-[11px] font-mono text-gray-300 overflow-x-auto">
            {embedSnippet}
          </pre>
          {inquiriesQuery.isSuccess && frameOrigins.length === 0 && (
            <p className="mt-2 p-2 rounded bg-amber-500/15 border border-amber-500/40 text-xs text-amber-200">
              {isDe
                ? 'Auf fremden Seiten blockiert der Browser das Widget noch: PrintLab erlaubt das Einbetten nur für eingetragene Adressen. Die Shop-Adresse in die Umgebungsvariable TRUSTED_FRAME_ORIGINS eintragen (z. B. https://mein-shop.de, mehrere mit Komma) und PrintLab neu starten.'
                : 'Browsers still block the widget on other sites: PrintLab only allows embedding for listed origins. Add your shop origin to the TRUSTED_FRAME_ORIGINS environment variable (e.g. https://my-shop.com, comma-separated) and restart PrintLab.'}
            </p>
          )}
          {frameOrigins.length > 0 && (
            <p className="mt-2 text-xs text-bambu-gray">
              {isDe ? 'Einbetten erlaubt für: ' : 'Embedding allowed for: '}
              <span className="font-mono text-gray-300">{frameOrigins.join(', ')}</span>
            </p>
          )}
        </div>

        {rows.length === 0 ? (
          <p className="text-xs text-bambu-gray">
            {isDe ? 'Noch keine Kundenanfragen über das Portal eingegangen.' : 'No portal inquiries yet.'}
          </p>
        ) : (
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {rows.map((inq) => (
              <div
                key={inq.inquiry_id}
                className="p-3 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary flex flex-wrap items-start justify-between gap-2"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="text-white font-medium text-xs flex flex-wrap items-center gap-2">
                    <span>{inq.name}</span>
                    <span className="text-bambu-gray font-normal">&lt;{inq.email}&gt;</span>
                    {inq.quote_id && (
                      <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 text-[10px] font-mono">
                        {inq.quote_id}
                      </span>
                    )}
                  </div>
                  {inq.notes && <p className="text-xs text-gray-300">{inq.notes}</p>}
                  <p className="text-[11px] text-bambu-gray">
                    {new Date(inq.created_at).toLocaleString()}
                  </p>
                </div>

                <select
                  aria-label="Inquiry status"
                  value={inq.status || 'received'}
                  disabled={statusMutation.isPending}
                  onChange={(e) =>
                    statusMutation.mutate({
                      inquiryId: inq.inquiry_id,
                      status: e.target.value as PortalInquiry['status'],
                    })
                  }
                  className="px-2 py-1 rounded bg-bambu-dark-secondary border border-bambu-dark-tertiary text-xs text-white"
                >
                  <option value="received">{isDe ? 'Eingegangen' : 'Received'}</option>
                  <option value="contacted">{isDe ? 'Kontaktiert' : 'Contacted'}</option>
                  <option value="quoted">{isDe ? 'Angebot gesendet' : 'Quoted'}</option>
                  <option value="done">{isDe ? 'Erledigt' : 'Done'}</option>
                </select>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
