import SwiftUI

struct ContentView: View {
    @StateObject private var bleManager = BLEPeripheralManager()
    @State private var customID: String = ""
    @AppStorage("savedCustomID") private var savedCustomID: String = ""

    var body: some View {
        NavigationView {
            VStack(spacing: 30) {

                // Status Section
                VStack(spacing: 10) {
                    Image(systemName: bleManager.isAdvertising ? "antenna.radiowaves.left.and.right" : "antenna.radiowaves.left.and.right.slash")
                        .font(.system(size: 60))
                        .foregroundColor(bleManager.isAdvertising ? .green : .gray)
                        .animation(.easeInOut, value: bleManager.isAdvertising)

                    Text(bleManager.statusMessage)
                        .font(.headline)
                        .foregroundColor(bleManager.isAdvertising ? .green : .secondary)

                    Text("Bluetooth: \(bleManager.bluetoothStateDescription)")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }
                .padding()

                // ID Input Section
                VStack(alignment: .leading, spacing: 10) {
                    Text("Your Custom Beacon ID")
                        .font(.headline)

                    TextField("Enter your ID (e.g., jennifer-iphone)", text: $customID)
                        .textFieldStyle(RoundedBorderTextFieldStyle())
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                        .disabled(bleManager.isAdvertising)

                    Text("This ID will be broadcast so your Python scanner can identify this device")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }
                .padding(.horizontal)

                // Control Buttons
                VStack(spacing: 15) {
                    Button(action: toggleAdvertising) {
                        HStack {
                            Image(systemName: bleManager.isAdvertising ? "stop.fill" : "play.fill")
                            Text(bleManager.isAdvertising ? "Stop Broadcasting" : "Start Broadcasting")
                        }
                        .frame(maxWidth: .infinity)
                        .padding()
                        .background(bleManager.isAdvertising ? Color.red : Color.blue)
                        .foregroundColor(.white)
                        .cornerRadius(10)
                    }
                    .disabled(customID.isEmpty || bleManager.bluetoothState != .poweredOn)

                    if !customID.isEmpty && customID != savedCustomID {
                        Button(action: saveID) {
                            HStack {
                                Image(systemName: "square.and.arrow.down")
                                Text("Save ID for Next Time")
                            }
                            .frame(maxWidth: .infinity)
                            .padding()
                            .background(Color.secondary.opacity(0.2))
                            .foregroundColor(.primary)
                            .cornerRadius(10)
                        }
                    }
                }
                .padding(.horizontal)

                Spacer()

                // Info Section
                VStack(spacing: 5) {
                    Text("Service UUID:")
                        .font(.caption)
                        .foregroundColor(.secondary)
                    Text(BLEPeripheralManager.serviceUUID.uuidString)
                        .font(.caption2)
                        .foregroundColor(.secondary)
                        .textSelection(.enabled)
                }
                .padding()
            }
            .padding()
            .navigationTitle("BLE Transmitter")
            .onAppear {
                if !savedCustomID.isEmpty && customID.isEmpty {
                    customID = savedCustomID
                }
            }
        }
    }

    private func toggleAdvertising() {
        if bleManager.isAdvertising {
            bleManager.stopAdvertising()
        } else {
            bleManager.startAdvertising(identifier: customID)
            savedCustomID = customID
        }
    }

    private func saveID() {
        savedCustomID = customID
    }
}

#Preview {
    ContentView()
}
