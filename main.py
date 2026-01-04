import network
import socket
import time
import json
from machine import Pin

# LED
led = Pin("LED", Pin.OUT)

# Button GPIO pins - adjust these to match your wiring
BUTTON_BANK_UP = 16
BUTTON_BANK_DOWN = 17
BUTTON_PATCH_1 = 18
BUTTON_PATCH_2 = 19
BUTTON_PATCH_3 = 20
BUTTON_PATCH_4 = 21

# Load network configuration
def load_config(filename="network_config.json"):
    try:
        with open(filename, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading config: {e}")
        return None

# Connect to WiFi
def connect_wifi(ssid, password):
    wlan = network.WLAN(network.STA_IF)
    wlan.active(False)
    time.sleep(1)
    wlan.active(True)
    time.sleep(1)
    
    # Force DHCP to clear any cached static IP
    wlan.ifconfig()
    time.sleep(1)
    
    print(f"Connecting to WiFi: {ssid}")
    wlan.connect(ssid, password)
    
    # Wait for connection with timeout, blink LED
    timeout = 30
    led_state = False
    while not wlan.isconnected() and timeout > 0:
        # Blink LED
        led_state = not led_state
        led.value(led_state)
        
        print(".", end="")
        time.sleep(1)
        timeout -= 1
    
    print()
    
    if wlan.isconnected():
        print("Connected successfully!")
        ifconfig = wlan.ifconfig()
        print(f"IP: {ifconfig[0]}")
        
        # Turn on LED to indicate connection
        led.on()
        print("LED turned on")
        
        return wlan
    else:
        print("Failed to connect to WiFi")
        led.off()
        return wlan

# Send UDP packet to change patch
def send_patch_change(sock, server_ip, server_port, patch_index):
    # Command 0x03 = change patch, followed by patch index
    packet = bytes([0x03, patch_index])
    try:
        sent = sock.sendto(packet, (server_ip, server_port))
        print(f"Patch {patch_index}")
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False

# Send bank change command
def send_bank_command(sock, server_ip, server_port, direction):
    # Command 0x01 = bank up, 0x02 = bank down
    cmd = 0x01 if direction == "up" else 0x02
    packet = bytes([cmd])
    try:
        sent = sock.sendto(packet, (server_ip, server_port))
        print(f"Bank {direction}")
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False

# Button class with debouncing
class Button:
    def __init__(self, pin_num, name, callback):
        self.pin = Pin(pin_num, Pin.IN, Pin.PULL_UP)
        self.name = name
        self.callback = callback
        self.last_state = 1  # 1 = not pressed (HIGH), 0 = pressed (LOW)
        self.triggered = False  # Track if we've already triggered for this press
        self.debounce_ms = 50  # 50ms debounce
        self.last_change = 0
    
    def check(self):
        current_state = self.pin.value()
        current_time = time.ticks_ms()
        
        # Check if state has changed
        if current_state != self.last_state:
            # Debounce: only accept change if enough time has passed
            if time.ticks_diff(current_time, self.last_change) > self.debounce_ms:
                self.last_state = current_state
                self.last_change = current_time
                
                # Button pressed (transition from HIGH to LOW)
                if current_state == 0 and not self.triggered:
                    self.triggered = True
                    print(f"[{self.name}] ", end="")
                    self.callback()
                    return True
                
                # Button released (transition from LOW to HIGH)
                elif current_state == 1:
                    self.triggered = False
        
        return False

# Main function
def main():
    print("=" * 50)
    print("FootProxy - Button Controller")
    print("=" * 50)
    
    # Load network configuration
    config = load_config()
    if not config:
        print("Failed to load network configuration")
        return
    
    comm_mode = config.get("communication_mode", "wifi")
    print(f"Communication mode: {comm_mode}")
    
    if comm_mode == "wifi":
        main_wifi(config)
    elif comm_mode == "ble":
        main_ble(config)
    else:
        print(f"Unknown communication mode: {comm_mode}")

def main_wifi(config):
    """Main function for WiFi mode"""
    print("Config loaded")
    
    # Connect to WiFi
    ssid = config.get("ssid", "BrainBox8_CoreAP")
    password = config.get("password", "abcd102030")
    
    wlan = connect_wifi(ssid, password)
    if not wlan:
        print("Cannot proceed without WiFi connection")
        return
    
    # Setup UDP socket
    server_ip = config.get("server_ip", "192.168.4.1")
    server_port = config.get("server_port", 5005)
    
    print(f"\nCreating UDP socket...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    print(f"Target: {server_ip}:{server_port}")
    
    run_button_loop(
        send_patch=lambda idx: send_patch_change(sock, server_ip, server_port, idx),
        send_bank=lambda dir: send_bank_command(sock, server_ip, server_port, dir),
        cleanup=lambda: sock.close()
    )

def main_ble(config):
    """Main function for BLE mode with auto-reconnect"""
    from ble_client import BLEClient
    
    print("Initializing BLE...")
    led.off()
    
    ble = BLEClient(target_name="BrainBox8")
    connected = [False]  # Use list to allow modification in nested functions
    reconnect_needed = [False]
    
    def on_connect(status):
        connected[0] = status
        if status:
            print("BLE connected!")
            led.on()
            reconnect_needed[0] = False
        else:
            print("BLE disconnected - will retry")
            led.off()
            reconnect_needed[0] = True
    
    def try_connect():
        """Attempt to scan and connect to BrainBox8"""
        print("Scanning for BrainBox8...")
        found = [False]
        
        def on_device_found(addr_type, addr, rssi):
            if not found[0]:
                print(f"Found BrainBox8! Connecting...")
                found[0] = True
                ble.connect(addr_type, addr, callback=on_connect)
                return True
        
        ble.scan(duration_ms=5000, callback=on_device_found)
        
        # Wait for connection
        timeout = 10
        while not connected[0] and timeout > 0:
            led.value(timeout % 2)  # Blink while connecting
            time.sleep(0.5)
            timeout -= 1
        
        return connected[0]
    
    # Initial connection attempt
    if not try_connect():
        print("Initial connection failed, will keep trying...")
        led.off()
    
    # Wait a bit for service discovery
    if connected[0]:
        time.sleep(2)
        if not ble.command_handle:
            print("Command characteristic not found!")
            ble.disconnect()
            return
    
    # Modified button loop with reconnection logic
    buttons = [
        Button(BUTTON_BANK_UP, "Bank Up", 
               lambda: ble.send_command(bytes([0x01])) if connected[0] else None),
        Button(BUTTON_BANK_DOWN, "Bank Down", 
               lambda: ble.send_command(bytes([0x02])) if connected[0] else None),
        Button(BUTTON_PATCH_1, "Patch 1", 
               lambda: ble.send_command(bytes([0x03, 0])) if connected[0] else None),
        Button(BUTTON_PATCH_2, "Patch 2", 
               lambda: ble.send_command(bytes([0x03, 1])) if connected[0] else None),
        Button(BUTTON_PATCH_3, "Patch 3", 
               lambda: ble.send_command(bytes([0x03, 2])) if connected[0] else None),
        Button(BUTTON_PATCH_4, "Patch 4", 
               lambda: ble.send_command(bytes([0x03, 3])) if connected[0] else None),
    ]
    
    print("\nButtons configured:")
    print(f"  GP{BUTTON_BANK_UP}  - Bank Up")
    print(f"  GP{BUTTON_BANK_DOWN}  - Bank Down")
    print(f"  GP{BUTTON_PATCH_1}  - Patch 1")
    print(f"  GP{BUTTON_PATCH_2}  - Patch 2")
    print(f"  GP{BUTTON_PATCH_3}  - Patch 3")
    print(f"  GP{BUTTON_PATCH_4}  - Patch 4")
    
    print("\n" + "=" * 50)
    print("Ready! Auto-reconnect enabled")
    print("Press Ctrl+C to stop")
    print("=" * 50 + "\n")
    
    reconnect_counter = 0
    try:
        while True:
            # Check for reconnection needed
            if reconnect_needed[0] and not connected[0]:
                reconnect_counter += 1
                if reconnect_counter >= 20:  # Try reconnect every 2 seconds (20 * 100ms)
                    reconnect_counter = 0
                    print("Attempting to reconnect...")
                    if try_connect():
                        time.sleep(2)  # Wait for service discovery
                        if ble.command_handle:
                            print("Reconnected successfully!")
                        else:
                            print("Service discovery failed, will retry")
                            ble.disconnect()
            
            # Check buttons if connected
            if connected[0]:
                for button in buttons:
                    button.check()
            
            # Small delay
            time.sleep_ms(100)
            
    except KeyboardInterrupt:
        print("\nStopping controller")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
    finally:
        ble.disconnect()
        print("Cleanup complete")
        print("=" * 50)

def run_button_loop(send_patch, send_bank, cleanup):
    """Run the button monitoring loop with provided send functions"""
    # Setup buttons with callbacks
    print("\nSetting up buttons...")
    buttons = [
        Button(BUTTON_BANK_UP, "Bank Up", 
               lambda: send_bank("up")),
        Button(BUTTON_BANK_DOWN, "Bank Down", 
               lambda: send_bank("down")),
        Button(BUTTON_PATCH_1, "Patch 1", 
               lambda: send_patch(0)),
        Button(BUTTON_PATCH_2, "Patch 2", 
               lambda: send_patch(1)),
        Button(BUTTON_PATCH_3, "Patch 3", 
               lambda: send_patch(2)),
        Button(BUTTON_PATCH_4, "Patch 4", 
               lambda: send_patch(3)),
    ]
    
    print("Buttons configured:")
    print(f"  GP{BUTTON_BANK_UP}  - Bank Up")
    print(f"  GP{BUTTON_BANK_DOWN}  - Bank Down")
    print(f"  GP{BUTTON_PATCH_1}  - Patch 1")
    print(f"  GP{BUTTON_PATCH_2}  - Patch 2")
    print(f"  GP{BUTTON_PATCH_3}  - Patch 3")
    print(f"  GP{BUTTON_PATCH_4}  - Patch 4")
    
    print("\n" + "=" * 50)
    print("Ready! Press buttons to control patches")
    print("Press Ctrl+C to stop")
    print("=" * 50 + "\n")
    
    try:
        while True:
            # Check all buttons
            for button in buttons:
                button.check()
            
            # Small delay to prevent CPU spinning
            time.sleep_ms(10)
            
    except KeyboardInterrupt:
        print("\nStopping controller")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
    finally:
        cleanup()
        print("Cleanup complete")
        print("=" * 50)

if __name__ == "__main__":
    main()
