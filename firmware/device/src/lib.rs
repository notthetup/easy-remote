//! Board support shared by the `remote` and `capture` binaries.
//!
//! Pin map (see docs/design.md):
//!
//! | Pad | GPIO | Use |
//! |---|---|---|
//! | D1 | GPIO1 | Warmer switch, active low, external pull-up, deep-sleep wake |
//! | D2 | GPIO2 | Cooler switch, same |
//! | D3 | GPIO21 | IR LED MOSFET gate (RMT TX channel 0) |
//! | D4 | GPIO22 | Feedback LED, active high |
//! | D5 | GPIO23 | IR receiver power, active high |
//! | D6 | GPIO16 | IR receiver output, active low (RMT RX channel 2) |

#![no_std]

use easy_remote_core::mitsubishi::{PULSES_PER_FRAME, REPEATS, STATE_LEN, pulses};
use esp_hal::{
    gpio::Level,
    rmt::{PulseCode, RxChannelConfig, TxChannelConfig},
    time::Rate,
};

/// RMT counter clock. At 1 MHz with a channel divider of 1, pulse lengths and carrier
/// periods are both in µs, whichever of the two clocks the carrier generator counts.
pub const RMT_CLOCK: Rate = Rate::from_mhz(1);

/// 1 MHz / (9 + 17) = 38.5 kHz carrier at 35 % duty.
const CARRIER_HIGH: u16 = 9;
const CARRIER_LOW: u16 = 17;

pub fn ir_tx_config() -> TxChannelConfig {
    TxChannelConfig::default()
        .with_clk_divider(1)
        .with_idle_output(true)
        .with_idle_output_level(Level::Low)
        .with_carrier_modulation(true)
        .with_carrier_high(CARRIER_HIGH)
        .with_carrier_low(CARRIER_LOW)
        .with_carrier_level(Level::High)
        // Channels 0 and 1 together: 96 codes of RAM, so refills have slack.
        .with_memsize(2)
}

pub fn ir_rx_config() -> RxChannelConfig {
    RxChannelConfig::default()
        .with_clk_divider(1)
        // Longer than any space inside a frame (1750 µs), shorter than the gap between repeats.
        .with_idle_threshold(10_000)
        .with_filter_threshold(100)
        .with_memsize(2)
}

/// RMT codes for a whole transmission: one code per mark/space pair, plus the end marker.
pub const TX_CODES: usize = REPEATS * PULSES_PER_FRAME / 2 + 1;

pub fn encode(state: &[u8; STATE_LEN]) -> [PulseCode; TX_CODES] {
    let mut codes = [PulseCode::end_marker(); TX_CODES];
    let mut it = pulses(state);
    for code in codes.iter_mut().take(TX_CODES - 1) {
        let (mark, space) = (it.next().unwrap(), it.next().unwrap());
        *code = PulseCode::new(Level::High, mark.us, Level::Low, space.us);
    }
    codes
}
