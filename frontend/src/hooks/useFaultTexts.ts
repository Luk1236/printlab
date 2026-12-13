import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { api, type HMSError } from '../api/client';

/** Fehlertext in der Sprache der Oberfläche; ohne Übersetzung bleibt der englische Text von Bambu Lab. */
export function useFaultTexts(printerId: number, errors: HMSError[]): (error: HMSError) => string | null {
  const { i18n } = useTranslation();
  const language = i18n.language || 'en';
  const codes = [...new Set(errors.filter((e) => e.full_code && e.description).map((e) => e.full_code!))].sort();
  const { data } = useQuery({
    queryKey: ['faultTexts', printerId, language, codes.join(',')],
    queryFn: () => api.getFaultTexts(printerId, language, codes),
    enabled: codes.length > 0 && !language.toLowerCase().startsWith('en'),
    staleTime: Infinity,
    retry: false,
  });
  return (error) => (error.full_code && data?.[error.full_code]) || error.description || null;
}
