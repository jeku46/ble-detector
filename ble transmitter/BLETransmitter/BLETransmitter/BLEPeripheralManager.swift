import Foundation
import CoreBluetooth
import Combine

class BLEPeripheralManager: NSObject, ObservableObject {

    // MARK: - Published Properties
    @Published var isAdvertising = false
    @Published var bluetoothState: CBManagerState = .unknown
    @Published var statusMessage = "Ready"

    // MARK: - Private Properties
    private var peripheralManager: CBPeripheralManager?
    private var customIdentifier: String = ""

    // Custom Service UUID - this stays constant so scanner can find us
    // The characteristic will contain our custom ID string
    static let serviceUUID = CBUUID(string: "B0E6A4BF-CCCC-FFFF-330C-0000000000F0")
    static let characteristicUUID = CBUUID(string: "B0E6A4BF-CCCC-FFFF-330C-0000000000F1")

    // MARK: - Initialization
    override init() {
        super.init()
        peripheralManager = CBPeripheralManager(delegate: self, queue: nil)
    }

    // MARK: - Public Methods
    func startAdvertising(identifier: String) {
        guard let peripheralManager = peripheralManager else {
            statusMessage = "Peripheral manager not initialized"
            return
        }

        guard peripheralManager.state == .poweredOn else {
            statusMessage = "Bluetooth is not powered on"
            return
        }

        // Stop any existing advertising
        if isAdvertising {
            stopAdvertising()
        }

        customIdentifier = identifier

        // Create characteristic with the custom ID
        let characteristic = CBMutableCharacteristic(
            type: BLEPeripheralManager.characteristicUUID,
            properties: [.read],
            value: identifier.data(using: .utf8),
            permissions: [.readable]
        )

        // Create service
        let service = CBMutableService(type: BLEPeripheralManager.serviceUUID, primary: true)
        service.characteristics = [characteristic]

        // Add service to peripheral manager
        peripheralManager.add(service)

        // Start advertising with local name containing the ID
        // Note: iOS may truncate the local name in advertisements
        let advertisementData: [String: Any] = [
            CBAdvertisementDataServiceUUIDsKey: [BLEPeripheralManager.serviceUUID],
            CBAdvertisementDataLocalNameKey: "BLE_\(identifier)"
        ]

        peripheralManager.startAdvertising(advertisementData)
        isAdvertising = true
        statusMessage = "Broadcasting: \(identifier)"
    }

    func stopAdvertising() {
        peripheralManager?.stopAdvertising()
        peripheralManager?.removeAllServices()
        isAdvertising = false
        statusMessage = "Stopped"
    }

    var bluetoothStateDescription: String {
        switch bluetoothState {
        case .unknown:
            return "Unknown"
        case .resetting:
            return "Resetting"
        case .unsupported:
            return "Unsupported"
        case .unauthorized:
            return "Unauthorized - Check Settings"
        case .poweredOff:
            return "Bluetooth Off"
        case .poweredOn:
            return "Ready"
        @unknown default:
            return "Unknown"
        }
    }
}

// MARK: - CBPeripheralManagerDelegate
extension BLEPeripheralManager: CBPeripheralManagerDelegate {

    func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
        bluetoothState = peripheral.state

        switch peripheral.state {
        case .poweredOn:
            statusMessage = "Bluetooth ready"
        case .poweredOff:
            statusMessage = "Please turn on Bluetooth"
            isAdvertising = false
        case .unauthorized:
            statusMessage = "Bluetooth permission denied"
            isAdvertising = false
        case .unsupported:
            statusMessage = "BLE not supported on this device"
        default:
            statusMessage = "Bluetooth state: \(bluetoothStateDescription)"
        }
    }

    func peripheralManagerDidStartAdvertising(_ peripheral: CBPeripheralManager, error: Error?) {
        if let error = error {
            statusMessage = "Error: \(error.localizedDescription)"
            isAdvertising = false
        } else {
            statusMessage = "Broadcasting: \(customIdentifier)"
        }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, didAdd service: CBService, error: Error?) {
        if let error = error {
            statusMessage = "Service error: \(error.localizedDescription)"
        }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveRead request: CBATTRequest) {
        // Respond to read requests with our custom identifier
        if request.characteristic.uuid == BLEPeripheralManager.characteristicUUID {
            if let data = customIdentifier.data(using: .utf8) {
                request.value = data
                peripheral.respond(to: request, withResult: .success)
            } else {
                peripheral.respond(to: request, withResult: .unlikelyError)
            }
        }
    }
}
