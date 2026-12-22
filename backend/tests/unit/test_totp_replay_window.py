"""Ein benutzter Zwei-Faktor-Code bleibt auch nach dem Wechsel des 30-Sekunden-Fensters verbraucht."""

from datetime import datetime, timezone

import pyotp
import pytest
from fastapi import HTTPException

from backend.app.api.routes import mfa
from backend.app.models.user_totp import UserTOTP

STEP = 60_000_000  # Zählerstand, an dem das Fenster beginnt


@pytest.fixture
def clock(monkeypatch):
    class _Clock(datetime):
        seconds = STEP * 30.0

        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(cls.seconds, tz=tz or timezone.utc)

    monkeypatch.setattr(mfa, "datetime", _Clock)
    return _Clock


@pytest.mark.parametrize("code_step", [STEP - 1, STEP, STEP + 1])
def test_counter_of_the_accepted_code_is_stored(clock, code_step):
    totp, record = pyotp.TOTP(pyotp.random_base32()), UserTOTP()
    mfa._assert_totp_not_replayed(totp, record, totp.generate_otp(code_step))
    assert record.last_totp_counter == code_step


def test_code_cannot_be_replayed_in_the_next_window(clock):
    totp, record = pyotp.TOTP(pyotp.random_base32()), UserTOTP()
    code = totp.generate_otp(STEP)
    clock.seconds = STEP * 30 + 29.9
    mfa._assert_totp_not_replayed(totp, record, code)
    clock.seconds = STEP * 30 + 30.1
    with pytest.raises(HTTPException) as error:
        mfa._assert_totp_not_replayed(totp, record, code)
    assert error.value.status_code == 400
    # Der nächste Code gilt weiterhin.
    mfa._assert_totp_not_replayed(totp, record, totp.generate_otp(STEP + 1))
