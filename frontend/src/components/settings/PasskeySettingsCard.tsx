import { useCallback, useEffect, useState } from 'react';
import { Fingerprint, KeyRound, Loader2, Plus, Trash2 } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../Card';
import { Button } from '../Button';
import { useToast } from '../../contexts/ToastContext';

interface PasskeyItem {
  credential_id: string;
  label: string;
  sign_count: number;
  created_at?: string | null;
  last_used_at?: string | null;
}

function b64urlToUint8Array(b64url: string): Uint8Array {
  const pad = '='.repeat((4 - (b64url.length % 4)) % 4);
  const raw = atob((b64url + pad).replace(/-/g, '+').replace(/_/g, '/'));
  const arr = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) arr[i] = raw.charCodeAt(i);
  return arr;
}

function bufferToB64url(buf: ArrayBuffer | Uint8Array): string {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function getAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PasskeySettingsCard() {
  const { showToast } = useToast();
  const [passkeys, setPasskeys] = useState<PasskeyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [registering, setRegistering] = useState(false);
  const [label, setLabel] = useState('');

  const webAuthnSupported =
    typeof window !== 'undefined' &&
    typeof window.PublicKeyCredential !== 'undefined' &&
    Boolean(navigator.credentials?.create);

  const loadPasskeys = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/v1/auth/passkeys', { headers: getAuthHeaders() });
      if (res.ok) {
        const data = (await res.json()) as { passkeys?: PasskeyItem[] };
        setPasskeys(data.passkeys ?? []);
      }
    } catch {
      // ignore if user is not authenticated yet
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPasskeys();
  }, [loadPasskeys]);

  const handleRegister = async () => {
    if (!webAuthnSupported) {
      showToast('WebAuthn wird in diesem Browser / Kontext (HTTPS/localhost) nicht unterstuetzt.', 'error');
      return;
    }
    setRegistering(true);
    try {
      const optRes = await fetch('/api/v1/auth/passkeys/register/options', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: JSON.stringify({ label: label.trim() || 'Passkey' }),
      });
      if (!optRes.ok) {
        throw new Error(`HTTP ${optRes.status}`);
      }
      const opts = await optRes.json();
      const publicKey: PublicKeyCredentialCreationOptions = {
        ...opts,
        challenge: b64urlToUint8Array(opts.challenge) as BufferSource,
        user: {
          ...opts.user,
          id: b64urlToUint8Array(opts.user.id) as BufferSource,
        },
        excludeCredentials: (opts.excludeCredentials ?? []).map((c: { id: string; type: 'public-key'; transports?: AuthenticatorTransport[] }) => ({
          ...c,
          id: b64urlToUint8Array(c.id) as BufferSource,
        })),
      };

      const cred = (await navigator.credentials.create({ publicKey })) as PublicKeyCredential | null;
      if (!cred) {
        throw new Error('Passkey-Erstellung abgebrochen');
      }
      const att = cred.response as AuthenticatorAttestationResponse;
      const spki = typeof att.getPublicKey === 'function' ? att.getPublicKey() : null;

      const verifyRes = await fetch('/api/v1/auth/passkeys/register/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: JSON.stringify({
          credential_id: bufferToB64url(cred.rawId),
          client_data_json: bufferToB64url(att.clientDataJSON),
          attestation_object: bufferToB64url(att.attestationObject),
          public_key_spki: spki ? bufferToB64url(spki) : null,
          label: label.trim() || 'Passkey',
          transports: typeof att.getTransports === 'function' ? att.getTransports() : [],
        }),
      });
      if (!verifyRes.ok) {
        const err = await verifyRes.json().catch(() => ({}));
        throw new Error((err as { detail?: string }).detail || `HTTP ${verifyRes.status}`);
      }
      setLabel('');
      showToast('Passkey gespeichert');
      await loadPasskeys();
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Passkey-Registrierung fehlgeschlagen', 'error');
    } finally {
      setRegistering(false);
    }
  };

  const handleDelete = async (credentialId: string) => {
    try {
      const res = await fetch(`/api/v1/auth/passkeys/${encodeURIComponent(credentialId)}`, {
        method: 'DELETE',
        headers: getAuthHeaders(),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      showToast('Passkey entfernt');
      await loadPasskeys();
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Passkey konnte nicht entfernt werden', 'error');
    }
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Fingerprint className="w-5 h-5 text-bambu-green" />
            <div>
              <h3 className="text-base font-semibold text-white">Passkeys / WebAuthn (FIDO2)</h3>
              <p className="text-xs text-bambu-gray">
                Hardware-Keys (YubiKey), Windows Hello, Touch ID oder Smartphone-Passkeys ohne Drittanbieter-Abhaengigkeit.
              </p>
            </div>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="z. B. MacBook Touch ID / YubiKey"
            className="flex-1 min-w-[200px] px-3 py-2 bg-bambu-dark border border-bambu-dark-tertiary rounded-lg text-sm text-white focus:border-bambu-green focus:outline-none"
          />
          <Button size="sm" onClick={handleRegister} disabled={registering || !webAuthnSupported}>
            {registering ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
            Passkey registrieren
          </Button>
        </div>

        {!webAuthnSupported && (
          <p className="text-xs text-amber-400">
            WebAuthn erfordert HTTPS oder localhost sowie einen modernen Browser.
          </p>
        )}

        {loading ? (
          <div className="flex items-center gap-2 text-xs text-bambu-gray py-2">
            <Loader2 className="w-4 h-4 animate-spin" /> Lade Passkeys...
          </div>
        ) : passkeys.length === 0 ? (
          <p className="text-xs text-bambu-gray">Noch kein Passkey registriert.</p>
        ) : (
          <div className="space-y-2">
            {passkeys.map((pk) => (
              <div
                key={pk.credential_id}
                className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg bg-bambu-dark border border-bambu-dark-tertiary"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <KeyRound className="w-4 h-4 text-bambu-green flex-shrink-0" />
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-white truncate">{pk.label}</p>
                    <p className="text-xs text-bambu-gray">
                      SignCount: {pk.sign_count}
                      {pk.created_at ? ` · ${new Date(pk.created_at).toLocaleDateString()}` : ''}
                    </p>
                  </div>
                </div>
                <Button variant="ghost" size="sm" onClick={() => handleDelete(pk.credential_id)}>
                  <Trash2 className="w-4 h-4 text-red-400" />
                </Button>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
