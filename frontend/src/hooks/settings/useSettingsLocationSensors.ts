import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api/client';
import { useToast } from '../../contexts/ToastContext';
import { inventoryLocationsQueryKey } from '../../utils/inventoryQueries';
import type { AppSettings, LocationHASensorReading } from '../../api/client';

/** Home-Assistant-Sensoren an Druckern und Lagerorten samt Live-Werten. */
export function useSettingsLocationSensors(activeTab: string, settings: AppSettings | undefined) {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const { showToast } = useToast();

  const [deleteLocationSensorsTarget, setDeleteLocationSensorsTarget] = useState<{
    locationName: string;
    sensorIds: number[];
  } | null>(null);

  const { data: haSensors } = useQuery({
    queryKey: ['haSensors'],
    queryFn: () => api.getHASensors(),
  });

  // Not polled — this is the sensor list (for the badge count and the
  // section below), not live readings. It only changes via create/edit/
  // delete, which already invalidate this key.
  const { data: locationHaSensors } = useQuery({
    queryKey: ['locationHaSensors'],
    queryFn: () => api.getLocationHASensors(),
  });

  const { data: haSensorLocations } = useQuery({
    queryKey: inventoryLocationsQueryKey,
    queryFn: api.getLocations,
    enabled: activeTab === 'sensors',
  });

  const locationSensorLocationIds = useMemo(
    () => Array.from(new Set((locationHaSensors ?? []).map((s) => s.location_id))),
    [locationHaSensors]
  );

  // Live readings (reachable-aware), fetched per location the same way
  // InventoryPage's table view and SpoolLocationFooter do — false to get
  // every bound sensor here, not just the ones marked to show on the
  // filament card. Same query key as those two (no 'all'/'cardOnly' suffix),
  // so navigating here after Inventory has already fetched a location is a
  // cache hit instead of a second request; navigating back does the same
  // for Inventory. Only runs while this tab is actually open.
  const locationSensorReadingsQueries = useQueries({
    queries: locationSensorLocationIds.map((locationId) => ({
      queryKey: ['locationHaSensorReadings', locationId],
      queryFn: () => api.getLocationHASensorReadings(locationId, false),
      enabled: activeTab === 'sensors',
      refetchInterval: activeTab === 'sensors' ? (settings?.location_sensor_poll_interval || 120) * 1000 : false,
    })),
  });

  const locationSensorReadingsById = useMemo(() => {
    const map = new Map<number, LocationHASensorReading>();
    for (const query of locationSensorReadingsQueries) {
      for (const reading of query.data ?? []) map.set(reading.id, reading);
    }
    return map;
  }, [locationSensorReadingsQueries]);

  const deleteLocationSensorsMutation = useMutation({
    mutationFn: async (sensorIds: number[]) => {
      for (const id of sensorIds) {
        await api.deleteLocationHASensor(id);
      }
    },
    onSuccess: () => {
      showToast(t('locationHaSensors.toast.deleted'), 'success');
    },
    onError: (err: Error) => {
      showToast(err.message, 'error');
    },
    // The mutation deletes sequentially; a failure partway through has
    // already deleted some sensors on the backend, so the cache needs
    // refreshing whether the mutation as a whole succeeded or failed —
    // otherwise the ones that did go through stay on screen as if nothing
    // happened.
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['locationHaSensors'] });
      queryClient.invalidateQueries({ queryKey: ['locationHaSensorReadings'] });
      setDeleteLocationSensorsTarget(null);
    },
  });

  return {
    deleteLocationSensorsTarget,
    setDeleteLocationSensorsTarget,
    haSensors,
    locationHaSensors,
    haSensorLocations,
    locationSensorReadingsById,
    deleteLocationSensorsMutation,
  };
}
