#!/usr/bin/env python3
"""
BLE Device Scanner with Distance Estimation
Scans for nearby Bluetooth Low Energy devices and estimates their distance.
Uses Kalman filtering for smoother RSSI values.
Publishes data via MQTT for consumption by other apps.
"""

import asyncio
import argparse
import json
from datetime import datetime, timezone

from bleak import BleakScanner
import paho.mqtt.client as mqtt


class MQTTPublisher:
    """MQTT client for publishing beacon data."""

    def __init__(self, broker: str, port: int, topic: str, username: str = None, password: str = None):
        self.broker = broker
        self.port = port
        self.topic = topic
        self.connected = False

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        if username and password:
            self.client.username_pw_set(username, password)

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.connected = True
            print(f"[MQTT] Connected to {self.broker}:{self.port}")
        else:
            print(f"[MQTT] Connection failed with code {rc}")

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.connected = False
        print("[MQTT] Disconnected")

    def connect(self):
        """Connect to the MQTT broker."""
        try:
            self.client.connect(self.broker, self.port, keepalive=60)
            self.client.loop_start()
        except Exception as e:
            print(f"[MQTT] Failed to connect: {e}")

    def publish(self, beacons: list):
        """Publish beacon data to MQTT topic."""
        if not self.connected:
            return

        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "beacons": beacons
        }

        try:
            self.client.publish(self.topic, json.dumps(payload), qos=1)
        except Exception as e:
            print(f"[MQTT] Publish error: {e}")

    def disconnect(self):
        """Disconnect from the MQTT broker."""
        self.client.loop_stop()
        self.client.disconnect()


# Global MQTT publisher (initialized in main if enabled)
mqtt_publisher: MQTTPublisher | None = None


class KalmanFilter:
    """
    Simple 1D Kalman filter for smoothing RSSI values.
    """

    def __init__(self, process_variance=1.0, measurement_variance=10.0, initial_estimate=-60.0):
        """
        Initialize the Kalman filter.

        Args:
            process_variance: How much we expect the value to change between measurements (Q)
            measurement_variance: How noisy our measurements are (R)
            initial_estimate: Starting estimate for the state
        """
        self.q = process_variance      # Process variance
        self.r = measurement_variance  # Measurement variance
        self.x = initial_estimate      # Current estimate
        self.p = 1.0                   # Estimate uncertainty

    def update(self, measurement: float) -> float:
        """
        Update the filter with a new measurement and return the filtered value.

        Args:
            measurement: New RSSI measurement

        Returns:
            Filtered RSSI value
        """
        # Prediction step
        # x_pred = x (state doesn't change in our simple model)
        p_pred = self.p + self.q

        # Update step
        k = p_pred / (p_pred + self.r)  # Kalman gain
        self.x = self.x + k * (measurement - self.x)
        self.p = (1 - k) * p_pred

        return self.x


# Dictionary to store Kalman filters for each beacon
beacon_filters: dict[str, KalmanFilter] = {}


def get_filtered_rssi(beacon_id: str, raw_rssi: int) -> float:
    """
    Get filtered RSSI value for a beacon using Kalman filter.

    Args:
        beacon_id: Unique identifier for the beacon
        raw_rssi: Raw RSSI measurement

    Returns:
        Filtered RSSI value
    """
    if beacon_id not in beacon_filters:
        # Create new filter initialized with current measurement
        beacon_filters[beacon_id] = KalmanFilter(
            process_variance=3.0,      # Higher = more responsive to movement
            measurement_variance=4.0,  # Lower = trusts measurements more
            initial_estimate=raw_rssi
        )

    return beacon_filters[beacon_id].update(raw_rssi)


# Apple's Bluetooth manufacturer ID
APPLE_COMPANY_ID = 0x004C  # 76 in decimal

# Custom BLE Transmitter app Service UUID (must match iOS app)
CUSTOM_BEACON_SERVICE_UUID = "b0e6a4bf-cccc-ffff-330c-0000000000f0"
CUSTOM_BEACON_NAME_PREFIX = "BLE_"

# Apple device type bytes (first byte after manufacturer ID)
APPLE_DEVICE_TYPES = {
    0x01: "Unknown Apple",
    0x02: "iBeacon",
    0x03: "AirPrint",
    0x05: "AirDrop",
    0x06: "HomeKit",
    0x07: "Proximity Pairing",
    0x08: "Hey Siri",
    0x09: "AirPlay",
    0x0A: "Unknown Apple",
    0x0B: "Watch Connection",
    0x0C: "Handoff",
    0x0D: "Wi-Fi Settings",
    0x0E: "Hotspot",
    0x0F: "Wi-Fi Join Network",
    0x10: "Nearby Action",
    0x12: "Nearby Info",
}


def identify_apple_device(manufacturer_data: dict) -> str | None:
    """
    Identify Apple devices from manufacturer data.

    Returns device type string if Apple device, None otherwise.
    """
    if APPLE_COMPANY_ID not in manufacturer_data:
        return None

    data = manufacturer_data[APPLE_COMPANY_ID]
    if len(data) < 1:
        return "Apple Device"

    device_type_byte = data[0]
    return APPLE_DEVICE_TYPES.get(device_type_byte, "Apple Device")


def identify_custom_beacon(service_uuids: list, local_name: str | None) -> str | None:
    """
    Identify our custom BLE Transmitter app beacon.

    Returns the custom ID if this is our beacon, None otherwise.
    """
    # Check by service UUID
    if service_uuids:
        for uuid in service_uuids:
            if str(uuid).lower() == CUSTOM_BEACON_SERVICE_UUID:
                # Extract custom ID from local name if available
                if local_name and local_name.startswith(CUSTOM_BEACON_NAME_PREFIX):
                    return local_name[len(CUSTOM_BEACON_NAME_PREFIX):]
                return "Custom Beacon"

    # Fallback: check by name prefix alone
    if local_name and local_name.startswith(CUSTOM_BEACON_NAME_PREFIX):
        return local_name[len(CUSTOM_BEACON_NAME_PREFIX):]

    return None


def estimate_distance(rssi: int, tx_power: int = -57) -> float:
    """
    Estimate distance in meters from RSSI value using log-distance path loss model.

    Args:
        rssi: Received Signal Strength Indicator (dBm)
        tx_power: Expected RSSI at 1 meter (calibrated: -57 dBm for iPhone BLE)

    Returns:
        Estimated distance in meters
    """
    if rssi == 0:
        return -1.0

    # Path loss exponent calibrated from real measurements
    # -39 dBm ≈ 0.1m (on desk), -70 dBm ≈ 5m
    n = 1.8

    distance = 10 ** ((tx_power - rssi) / (10 * n))
    return round(distance, 2)


def get_distance_category(distance: float) -> str:
    """Categorize distance for easier interpretation."""
    if distance < 0:
        return "Unknown"
    elif distance < 1:
        return "Immediate"
    elif distance < 3:
        return "Near"
    elif distance < 10:
        return "Medium"
    else:
        return "Far"


async def scan_ble_devices():
    """
    Continuously scan for BLE devices and display only custom beacons with distance estimates.
    Updates every second.
    """
    print("\nStarting continuous scan... (Press Ctrl+C to stop)\n")

    while True:
        devices = await BleakScanner.discover(timeout=1.0, return_adv=True)

        # Clear screen and move cursor to top
        print("\033[2J\033[H", end="")
        print("=" * 55)
        print("        My BLE Beacon Scanner (Live)")
        print("=" * 55)
        print("        Press Ctrl+C to stop\n")

        if not devices:
            print("Scanning...")
            continue

        # Find only our custom beacons
        custom_beacons = []

        for device, (ble_device, adv_data) in devices.items():
            custom_id = identify_custom_beacon(adv_data.service_uuids, adv_data.local_name)
            if custom_id:
                raw_rssi = adv_data.rssi if adv_data.rssi else 0
                # Apply Kalman filter to smooth RSSI
                filtered_rssi = get_filtered_rssi(custom_id, raw_rssi)
                # Calculate distance from filtered RSSI
                distance = estimate_distance(filtered_rssi)
                category = get_distance_category(distance)
                custom_beacons.append({
                    "id": custom_id,
                    "address": ble_device.address,
                    "raw_rssi": raw_rssi,
                    "filtered_rssi": round(filtered_rssi, 1),
                    "distance": distance,
                    "category": category
                })

        # Sort by distance (closest first)
        custom_beacons.sort(key=lambda x: x["distance"])

        if not custom_beacons:
            print("No beacons found...")
            print("\nMake sure your BLE Transmitter app is broadcasting!")
            continue

        print(f"Found {len(custom_beacons)} beacon(s):\n")
        print(f"{'ID':<18} {'Distance':>9} {'Category':<10} {'Raw':>6} {'Filtered':>9}")
        print("-" * 60)

        for beacon in custom_beacons:
            print(f"{beacon['id']:<18} {beacon['distance']:>6.2f} m  {beacon['category']:<10} {beacon['raw_rssi']:>4}   {beacon['filtered_rssi']:>6.1f} dBm")

        # Publish to MQTT if enabled
        if mqtt_publisher:
            mqtt_data = [
                {
                    "id": b["id"],
                    "distance_m": b["distance"],
                    "rssi_raw": b["raw_rssi"],
                    "rssi_filtered": b["filtered_rssi"],
                    "category": b["category"]
                }
                for b in custom_beacons
            ]
            mqtt_publisher.publish(mqtt_data)


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="BLE Beacon Scanner with MQTT publishing",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                              # Scan without MQTT
  %(prog)s --mqtt-broker localhost      # Publish to local mosquitto
  %(prog)s --mqtt-broker broker.hivemq.com --mqtt-port 1883
        """
    )

    parser.add_argument(
        "--mqtt-broker",
        help="MQTT broker hostname (enables MQTT publishing)"
    )
    parser.add_argument(
        "--mqtt-port",
        type=int,
        default=1883,
        help="MQTT broker port (default: 1883)"
    )
    parser.add_argument(
        "--mqtt-topic",
        default="ble/beacons",
        help="MQTT topic to publish to (default: ble/beacons)"
    )
    parser.add_argument(
        "--mqtt-username",
        help="MQTT username (if required)"
    )
    parser.add_argument(
        "--mqtt-password",
        help="MQTT password (if required)"
    )

    return parser.parse_args()


def main():
    """Main entry point."""
    global mqtt_publisher

    args = parse_args()

    # Initialize MQTT if broker is specified
    if args.mqtt_broker:
        mqtt_publisher = MQTTPublisher(
            broker=args.mqtt_broker,
            port=args.mqtt_port,
            topic=args.mqtt_topic,
            username=args.mqtt_username,
            password=args.mqtt_password
        )
        mqtt_publisher.connect()
        print(f"[MQTT] Publishing to {args.mqtt_broker}:{args.mqtt_port} topic: {args.mqtt_topic}")

    try:
        asyncio.run(scan_ble_devices())
    except KeyboardInterrupt:
        print("\n\nScan stopped.")
    except Exception as e:
        print(f"\nError during scan: {e}")
        print("\nMake sure Bluetooth is enabled and you have the required permissions.")
        print("On macOS: System Settings > Privacy & Security > Bluetooth")
    finally:
        if mqtt_publisher:
            mqtt_publisher.disconnect()


if __name__ == "__main__":
    main()
