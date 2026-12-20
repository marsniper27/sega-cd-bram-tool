// Sega CD BRAM Bridge (ATmega328P Nano, including clones with the old bootloader)
// D2..D5 = Port 2 pins 1..4 (D0..D3)
// D6     = Port 2 pin 6 (TL, driven by the Nano)
// D7     = Port 2 pin 7 (TH, driven by the console)
//
// USB serial, 115200 baud:
//  - At boot the bridge prints SCD-BRIDGE v3
//      D2 ask the console to dump 32 KB, C2 ask the console to receive a 32 KB restore
//  - PC command frame: A5 43 4D <cmd> <cmd xor FF>
//      01 ping, reply K
//      D1 ask the console to dump, reply K when the console accepted it, E on timeout
//      C1 ask the console to receive a restore, same replies
//  - After a C1 command, raw restore bytes are forwarded and each byte is echoed
//    once the console has taken it. Keep at most 32 bytes in flight.
//  - Dump bytes from the console are forwarded as they arrive.
//  - A raw restore still works if the user presses C on the console first.

const uint8_t dataPins[4] = {2, 3, 4, 5};
const uint8_t pinTL = 6;
const uint8_t pinTH = 7;

const uint8_t CMD_PING = 0x01;
const uint8_t CMD_DUMP = 0xD1;
const uint8_t CMD_RESTORE = 0xC1;
const uint8_t CMD_DUMP_32K = 0xD2;
const uint8_t CMD_RESTORE_32K = 0xC2;

void setBusInput() {
  for (uint8_t i = 0; i < 4; i++) pinMode(dataPins[i], INPUT_PULLUP);
}

void setBusOutput(uint8_t nibble) {
  for (uint8_t i = 0; i < 4; i++) {
    pinMode(dataPins[i], OUTPUT);
    digitalWrite(dataPins[i], (nibble >> i) & 0x01);
  }
}

bool waitTH(uint8_t level, unsigned long timeoutMs) {
  unsigned long start = millis();
  while (digitalRead(pinTH) != level) {
    if (timeoutMs && (millis() - start) > timeoutMs) return false;
  }
  return true;
}

bool waitTHLevel(uint8_t level, unsigned long timeoutMs) {
  unsigned long start = millis();
  while (digitalRead(pinTH) != level) {
    if (Serial.available()) return false;
    if ((millis() - start) > timeoutMs) return false;
  }
  return true;
}

bool sendNibble(uint8_t nibble, unsigned long timeoutMs) {
  setBusOutput(nibble & 0x0F);
  digitalWrite(pinTL, LOW);
  if (!waitTH(LOW, timeoutMs)) {
    digitalWrite(pinTL, HIGH);
    setBusInput();
    return false;
  }
  digitalWrite(pinTL, HIGH);
  if (!waitTH(HIGH, timeoutMs)) {
    setBusInput();
    return false;
  }
  return true;
}

bool sendByte(uint8_t value, unsigned long timeoutMs) {
  if (!sendNibble(value >> 4, timeoutMs)) return false;
  if (!sendNibble(value & 0x0F, timeoutMs)) return false;
  setBusInput();
  return true;
}

bool readExact(uint8_t *buf, uint8_t count, unsigned long timeoutMs) {
  unsigned long start = millis();
  for (uint8_t i = 0; i < count; i++) {
    while (!Serial.available()) {
      if ((millis() - start) > timeoutMs) return false;
    }
    buf[i] = Serial.read();
  }
  return true;
}

void setup() {
  Serial.begin(115200);
  setBusInput();
  pinMode(pinTH, INPUT_PULLUP);
  pinMode(pinTL, OUTPUT);
  digitalWrite(pinTL, HIGH);
  Serial.print(F("SCD-BRIDGE v3\n"));
}

void loop() {
  if (Serial.available() > 0) {
    uint8_t first = Serial.read();
    // A restore image also starts with 0xA5. Only "A5 C M" is a PC command.
    if (first == 0xA5) {
      unsigned long start = millis();
      while (!Serial.available()) {
        if ((millis() - start) > 50) break;
      }
      if (!Serial.available() || Serial.peek() != 0x43) {
        sendByte(first, 0);
        Serial.write(first);
        return;
      }
      uint8_t rest[4];
      if (!readExact(rest, 4, 200)) return;
      if (rest[0] != 0x43 || rest[1] != 0x4D || (rest[2] ^ rest[3]) != 0xFF) {
        Serial.write('E');
        return;
      }
      uint8_t cmd = rest[2];
      if (cmd == CMD_PING) {
        Serial.write('K');
        return;
      }
      if (cmd == CMD_DUMP || cmd == CMD_RESTORE || cmd == CMD_DUMP_32K || cmd == CMD_RESTORE_32K) {
        Serial.write(sendByte(cmd, 4000) ? 'K' : 'E');
        return;
      }
      Serial.write('E');
      return;
    }

    // Raw restore byte. No timeout: the console may still be waiting for C.
    sendByte(first, 0);
    Serial.write(first);
    return;
  }

  if (digitalRead(pinTH) == LOW) {
    setBusInput();
    uint8_t highNib = 0, lowNib = 0;
    for (uint8_t i = 0; i < 4; i++) highNib |= (digitalRead(dataPins[i]) << i);
    digitalWrite(pinTL, LOW);
    if (!waitTHLevel(HIGH, 100)) {
      digitalWrite(pinTL, HIGH);
      return;
    }
    digitalWrite(pinTL, HIGH);

    if (!waitTHLevel(LOW, 50)) return;
    for (uint8_t i = 0; i < 4; i++) lowNib |= (digitalRead(dataPins[i]) << i);
    digitalWrite(pinTL, LOW);
    if (!waitTHLevel(HIGH, 100)) {
      digitalWrite(pinTL, HIGH);
      return;
    }
    digitalWrite(pinTL, HIGH);

    Serial.write((highNib << 4) | lowNib);
  }
}
