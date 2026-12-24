import { describe, expect, it } from 'vitest';
import type { HMSError } from '../../api/client';
import { faultChoices, faultNeedsAttention, faultsToPrompt } from '../../utils/faultRules';

const fault = (over: Partial<HMSError>): HMSError => ({
  attr: 0x0c008009, code: '0x8009', severity: 2, full_code: '0C008009', description: 'Marker not found.', actions: [], ...over,
});
const notice = fault({ full_code: '0300970000030001', severity: 3, description: 'The top cover is open.' });

describe('faultChoices', () => {
  it('offers ignore and stop for a paused print when the catalogue has nothing', () => {
    expect(faultChoices(fault({}), [fault({})], 'PAUSE')).toEqual({
      catalogue: [], ignore: true, stop: true, dismiss: false, blocked: false,
    });
  });

  it('does not repeat what the catalogue already offers', () => {
    const plate = fault({ actions: ['PROBLEM_SOLVED_RESUME', 'IGNORE_RESUME', 'STOP_PRINTING'] });
    expect(faultChoices(plate, [plate], 'PAUSE')).toMatchObject({ ignore: false, stop: false });
  });

  it('drops buttons that would do nothing and fills the gap', () => {
    const helper = fault({ actions: ['CHECK_ASSISTANT'] });
    expect(faultChoices(helper, [helper], 'PAUSE')).toMatchObject({ catalogue: [], ignore: true, stop: true });
  });

  it('never offers ignore while a fault that stops the task is present', () => {
    const heater = fault({ severity: 1, full_code: '0300010000010001' });
    expect(faultChoices(heater, [heater], 'PAUSE')).toMatchObject({ ignore: false, stop: true, blocked: true });
    expect(faultChoices(fault({}), [fault({}), heater], 'PAUSE')).toMatchObject({ ignore: false, blocked: false });
  });

  it('only closes the message once no print is running', () => {
    expect(faultChoices(fault({}), [fault({})], 'FAILED')).toMatchObject({ ignore: false, stop: false, dismiss: true });
    expect(faultChoices(notice, [notice], 'IDLE').dismiss).toBe(false);
    expect(faultChoices(fault({}), [fault({})], undefined)).toMatchObject({ ignore: false, stop: false, dismiss: false });
  });
});

describe('what is shown', () => {
  it('shows a fault without text while it holds the print', () => {
    const silent = fault({ description: null, full_code: '0500060000020070' });
    expect(faultNeedsAttention(silent, 'PAUSE')).toBe(true);
    expect(faultNeedsAttention(silent, 'RUNNING')).toBe(false);
  });

  it('opens by itself for what the printer shows as a dialog, not for notices or passing warnings', () => {
    const warning = fault({ full_code: '050003000002000E' });
    expect(faultsToPrompt([fault({}), notice, warning], 'RUNNING')).toEqual([fault({})]);
    expect(faultsToPrompt([warning], 'PAUSE')).toEqual([warning]);
  });
});
