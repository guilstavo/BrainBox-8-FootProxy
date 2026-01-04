import bluetooth
from micropython import const
import struct
import time

# BLE UUIDs - must match the server
_SERVICE_UUID = bluetooth.UUID(0x1815)
_COMMAND_CHAR_UUID = bluetooth.UUID(0x2A56)

_IRQ_SCAN_RESULT = const(5)
_IRQ_SCAN_DONE = const(6)
_IRQ_PERIPHERAL_CONNECT = const(7)
_IRQ_PERIPHERAL_DISCONNECT = const(8)
_IRQ_GATTC_SERVICE_RESULT = const(9)
_IRQ_GATTC_SERVICE_DONE = const(10)
_IRQ_GATTC_CHARACTERISTIC_RESULT = const(11)
_IRQ_GATTC_CHARACTERISTIC_DONE = const(12)
_IRQ_GATTC_WRITE_DONE = const(17)


class BLEClient:
    def __init__(self, target_name="BrainBox8"):
        self.target_name = target_name
        self.ble = bluetooth.BLE()
        self.ble.active(True)
        self.ble.irq(self._irq)
        
        self.conn_handle = None
        self.command_handle = None
        self.addr_type = None
        self.addr = None
        
        self.scan_callback = None
        self.connect_callback = None
        
        print(f"BLE Client initialized, searching for '{target_name}'")

    def scan(self, duration_ms=5000, callback=None):
        """Scan for BLE devices"""
        self.scan_callback = callback
        self.ble.gap_scan(duration_ms, 30000, 30000)
        print(f"Scanning for {duration_ms}ms...")

    def connect(self, addr_type, addr, callback=None):
        """Connect to a BLE peripheral"""
        self.connect_callback = callback
        self.addr_type = addr_type
        self.addr = addr
        self.ble.gap_connect(addr_type, addr)
        print(f"Connecting to {addr}...")

    def disconnect(self):
        """Disconnect from peripheral"""
        if self.conn_handle is not None:
            self.ble.gap_disconnect(self.conn_handle)
            self.conn_handle = None
            self.command_handle = None

    def discover_services(self):
        """Discover services and characteristics"""
        if self.conn_handle is None:
            print("Not connected")
            return False
        
        self.ble.gattc_discover_services(self.conn_handle)
        return True

    def send_command(self, command_bytes):
        """Send a command to the server"""
        if self.command_handle is None:
            print("Command characteristic not found")
            return False
        
        if self.conn_handle is None:
            print("Not connected")
            return False
        
        try:
            self.ble.gattc_write(self.conn_handle, self.command_handle, command_bytes, 1)
            return True
        except Exception as e:
            print(f"Write error: {e}")
            return False

    def is_connected(self):
        """Check if connected"""
        return self.conn_handle is not None

    def _irq(self, event, data):
        if event == _IRQ_SCAN_RESULT:
            addr_type, addr, adv_type, rssi, adv_data = data
            # Decode name from advertising data
            name = self._decode_name(adv_data)
            if name and name == self.target_name:
                print(f"Found '{name}' (RSSI: {rssi})")
                if self.scan_callback:
                    self.scan_callback(addr_type, addr, rssi)
                    
        elif event == _IRQ_SCAN_DONE:
            print("Scan complete")
            
        elif event == _IRQ_PERIPHERAL_CONNECT:
            conn_handle, addr_type, addr = data
            self.conn_handle = conn_handle
            print(f"Connected (handle: {conn_handle})")
            # Start service discovery
            self.discover_services()
            if self.connect_callback:
                self.connect_callback(True)
                
        elif event == _IRQ_PERIPHERAL_DISCONNECT:
            conn_handle, addr_type, addr = data
            self.conn_handle = None
            self.command_handle = None
            print(f"Disconnected (handle: {conn_handle})")
            if self.connect_callback:
                self.connect_callback(False)
                
        elif event == _IRQ_GATTC_SERVICE_RESULT:
            conn_handle, start_handle, end_handle, uuid = data
            if uuid == _SERVICE_UUID:
                print(f"Found service: {uuid}")
                
        elif event == _IRQ_GATTC_SERVICE_DONE:
            conn_handle, status = data
            # Discover characteristics
            if self.conn_handle is not None:
                self.ble.gattc_discover_characteristics(self.conn_handle, 1, 0xFFFF)
            
        elif event == _IRQ_GATTC_CHARACTERISTIC_RESULT:
            conn_handle, def_handle, value_handle, properties, uuid = data
            if uuid == _COMMAND_CHAR_UUID:
                self.command_handle = value_handle
                print(f"Found command characteristic (handle: {value_handle})")
                
        elif event == _IRQ_GATTC_CHARACTERISTIC_DONE:
            conn_handle, status = data
            print("Service discovery complete")
            if self.command_handle:
                print("Ready to send commands!")
            else:
                print("Warning: Command characteristic not found")
                
        elif event == _IRQ_GATTC_WRITE_DONE:
            conn_handle, value_handle, status = data
            # Write completed (silent, happens frequently)
            pass

    def _decode_name(self, adv_data):
        """Decode device name from advertising data"""
        i = 0
        while i < len(adv_data):
            length = adv_data[i]
            if length == 0:
                break
            ad_type = adv_data[i + 1]
            # 0x09 = Complete Local Name
            if ad_type == 0x09:
                return bytes(adv_data[i + 2:i + 1 + length]).decode('utf-8')
            i += 1 + length
        return None
