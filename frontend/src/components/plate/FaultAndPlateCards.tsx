import { FaultAutoIgnoreCard } from '../FaultAutoIgnoreCard';
import { BuildPlatesCard } from './BuildPlatesCard';

/** Beides gehört zusammen: Fehler vorab ignorieren, für den Drucker oder nur für eine Platte. */
export function FaultAndPlateCards() {
  return (
    <>
      <FaultAutoIgnoreCard />
      <BuildPlatesCard />
    </>
  );
}
