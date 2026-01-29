import subprocess
import re
import random
import time
import shutil
import numpy as np

# Try to import rtlsdr
try:
    from rtlsdr import RtlSdr
    HAS_RTLSDR = True
except ImportError:
    HAS_RTLSDR = False
except Exception:
    # Handle other exceptions like missing librtlsdr
    HAS_RTLSDR = False

class Scanner:
    def __init__(self, interface='wlan0', dummy_mode=False):
        self.interface = interface
        self.dummy_mode = dummy_mode

        # Check if iw or nmcli is available
        self.use_iw = shutil.which('iw') is not None
        self.use_nmcli = shutil.which('nmcli') is not None

    def scan_wifi(self):
        """
        Scans for WiFi networks.
        Returns a list of dictionaries:
        [{'ssid': 'MyWifi', 'bssid': '00:11:22:33:44:55', 'rssi': -50}, ...]
        """
        if self.dummy_mode:
            return self._dummy_scan_wifi()

        if self.use_iw:
            return self._scan_wifi_iw()
        elif self.use_nmcli:
            return self._scan_wifi_nmcli()
        else:
            print("No wifi tool found (iw or nmcli). Falling back to dummy.")
            return self._dummy_scan_wifi()

    def _scan_wifi_iw(self):
        try:
            # sudo iw dev wlan0 scan
            # Note: This usually requires sudo.
            cmd = ['sudo', 'iw', 'dev', self.interface, 'scan']
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"Error executing iw: {result.stderr}")
                return []
            return self._parse_iw_output(result.stdout)
        except Exception as e:
            print(f"Exception during iw scan: {e}")
            return []

    def _parse_iw_output(self, output):
        networks = []
        current_net = {}

        for line in output.split('\n'):
            line = line.strip()
            if line.startswith('BSS '):
                if current_net:
                    networks.append(current_net)
                current_net = {'bssid': line.split(' ')[1].split('(')[0]}
            elif line.startswith('SSID: '):
                current_net['ssid'] = line.split('SSID: ')[1]
            elif line.startswith('signal: '):
                # format: signal: -80.00 dBm
                parts = line.split(' ')
                if len(parts) >= 2:
                    try:
                        current_net['rssi'] = float(parts[1])
                    except ValueError:
                        pass
        if current_net:
            networks.append(current_net)
        return networks

    def _scan_wifi_nmcli(self):
        # nmcli -t -f SSID,BSSID,SIGNAL dev wifi
        try:
            cmd = ['nmcli', '-t', '-f', 'SSID,BSSID,SIGNAL', 'dev', 'wifi']
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"Error executing nmcli: {result.stderr}")
                return []

            networks = []
            for line in result.stdout.split('\n'):
                if not line: continue
                # nmcli escapes colons with backslash, so splitting is tricky.
                # Simplified splitting for now, assuming no escaped colons in SSID
                # format: SSID:BSSID:SIGNAL
                parts = line.rsplit(':', 2)
                if len(parts) == 3:
                    ssid, bssid, signal = parts
                    # signal in nmcli is percentage usually, map to rssi roughly
                    # or is it dBm? Documentation says "signal strength".
                    # Often it's 0-100.
                    # Mapping 100 -> -50, 0 -> -100
                    try:
                        sig_val = int(signal)
                        rssi = (sig_val / 2) - 100
                        networks.append({'ssid': ssid, 'bssid': bssid, 'rssi': rssi})
                    except ValueError:
                        pass
            return networks
        except Exception as e:
            print(f"Exception during nmcli scan: {e}")
            return []

    def _dummy_scan_wifi(self):
        time.sleep(0.5) # Simulate scan time
        count = random.randint(3, 10)
        networks = []
        for i in range(count):
            networks.append({
                'ssid': f'Dummy_WiFi_{i}',
                'bssid': f'00:11:22:33:44:{i:02x}',
                'rssi': random.randint(-90, -30)
            })
        return networks

    def scan_spectrum(self):
        """
        Scans spectrum using RTL-SDR.
        Returns noise floor value (dB).
        """
        if self.dummy_mode or not HAS_RTLSDR:
            return self._dummy_scan_spectrum()

        try:
            # Configure SDR
            sdr = RtlSdr()
            sdr.sample_rate = 2.048e6
            sdr.center_freq = 2.44e9 # 2.44 GHz
            sdr.gain = 'auto'

            samples = sdr.read_samples(1024)
            sdr.close()

            # Calculate average power in dB
            # Power = |sample|^2
            # We want average power
            power = np.abs(samples)**2
            avg_power = np.mean(power)

            # Convert to dB (relative)
            if avg_power > 0:
                noise_db = 10 * np.log10(avg_power)
            else:
                noise_db = -100

            return noise_db

        except Exception as e:
            print(f"Error with RTL-SDR: {e}. Falling back to dummy.")
            return self._dummy_scan_spectrum()

    def _dummy_scan_spectrum(self):
        time.sleep(0.2)
        # Random noise floor between -80 and -40 dB
        return random.uniform(-80, -40)
