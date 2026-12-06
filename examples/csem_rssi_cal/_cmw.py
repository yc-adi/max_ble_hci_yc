"""
_cmw.py

Minimal control of the R&S CMW270 GPRF generator as a CW source, over a raw SCPI
socket (port 5025). No VISA package is needed, and the SCPI port asks for no login.

Only what the RSSI calibration needs: CW mode, frequency, level, output on/off.
Every write is followed by SYST:ERR:ALL?, so a rejected command raises at once.

The CMW in the lab drops off the network now and then for up to a minute (seen on
2026-12-02, cause not known). A failed exchange is therefore retried: the socket is
reopened and the same command is sent again, for up to retry_s seconds. Every
command used here sets a value or asks for one, so sending it twice is harmless.

Checked on: Rohde&Schwarz,CMW,1201.0002k75/101241, firmware 3.7.160.
"""
import logging
import socket
import time

log = logging.getLogger("csem_rssi_cal")

DEFAULT_HOST = "10.20.16.7"
DEFAULT_PORT = 5025

GEN = "SOUR:GPRF:GEN1"
# Settings that are saved at connect and written back by close().
SAVED_SETTINGS = ("BBM", "RFS:FREQ", "RFS:LEV", "RFS:EATT")


class Cmw:
    """CW generator of the CMW (GPRF generator 1)."""

    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_PORT, timeout=5.0, retry_s=90.0):
        self.address = (host, port)
        self.timeout = timeout
        self.retry_s = retry_s
        self.sock = None
        self.file = None
        self.saved = {}
        self.idn = self.query("*IDN?")
        self.write("*CLS")

    def _connect(self):
        self._disconnect()
        self.sock = socket.create_connection(self.address, timeout=self.timeout)
        self.file = self.sock.makefile("rwb", buffering=0)

    def _disconnect(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.file = None

    def _send(self, cmd):
        self.file.write((cmd + "\n").encode())

    def query(self, cmd):
        """Send a query, return the answer as text. Reconnects and retries on failure."""
        deadline = time.monotonic() + self.retry_s
        while True:
            try:
                if self.sock is None:
                    self._connect()
                self._send(cmd)
                answer = self.file.readline()
                if not answer:
                    raise ConnectionError("connection closed by the CMW")
                return answer.decode().strip()
            except OSError as err:
                self._disconnect()
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"CMW not reachable for {self.retry_s:.0f} s ('{cmd}'): {type(err).__name__}: {err}") from err
                log.warning("CMW: '%s' failed (%s), retrying", cmd, type(err).__name__)
                time.sleep(2.0)

    def write(self, cmd):
        """Send a command and raise if the CMW reports an error for it."""
        # One line, so that a retry after a dropout sends the command again as well.
        err = self.query(f"{cmd};:SYST:ERR:ALL?")
        if not err.startswith("0,"):
            raise RuntimeError(f"CMW rejected '{cmd}': {err}")

    def routing(self):
        """Signal path of the generator, for example 'SAL,"No Connection",RF1C,TX1'."""
        return self.query("ROUT:GPRF:GEN1?")

    def save_settings(self):
        """Remember the generator settings, close() writes them back."""
        for name in SAVED_SETTINGS:
            self.saved[name] = self.query(f"{GEN}:{name}?")
        log.info("CMW settings before the test: %s", self.saved)

    def setup_cw(self, freq_hz, level_dbm):
        """Output off, CW mode, external attenuation 0, frequency and level."""
        self.write(f"{GEN}:STAT OFF")
        self.write(f"{GEN}:BBM CW")
        self.write(f"{GEN}:RFS:EATT 0")
        self.write(f"{GEN}:RFS:FREQ {freq_hz:.0f}")
        self.set_level(level_dbm)

    def set_level(self, level_dbm):
        """Set the generator level (dBm at the CMW connector) and wait until it is done."""
        self.write(f"{GEN}:RFS:LEV {level_dbm:.2f}")
        self.query("*OPC?")

    def level(self):
        """Generator level read back from the CMW, in dBm."""
        return float(self.query(f"{GEN}:RFS:LEV?"))

    def frequency(self):
        """Generator frequency read back from the CMW, in Hz."""
        return float(self.query(f"{GEN}:RFS:FREQ?"))

    def output(self, on):
        """Switch the RF output and return the state the CMW reports (ON or OFF)."""
        self.write(f"{GEN}:STAT {'ON' if on else 'OFF'}")
        self.query("*OPC?")
        return self.query(f"{GEN}:STAT?")

    def close(self):
        """Output off, settings back to what they were, front panel back to local."""
        try:
            self.write(f"{GEN}:STAT OFF")
            for name, value in self.saved.items():
                self.write(f"{GEN}:{name} {value}")
            log.info("CMW: output OFF, settings restored")
            self._send("&GTL")
        except Exception as err:  # pylint: disable=broad-except
            log.warning("CMW cleanup failed: %s: %s", type(err).__name__, err)
        finally:
            self._disconnect()
