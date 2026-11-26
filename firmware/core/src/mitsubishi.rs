//! Mitsubishi Electric 144-bit IR protocol (`MITSUBISHI_AC` in IRremoteESP8266).
//!
//! Byte layout and timings follow `ir_Mitsubishi.h` / `ir_Mitsubishi.cpp` in
//! IRremoteESP8266. Only the fields this remote needs are exposed: power on,
//! cool, fan auto, vane auto, and the temperature. Not yet verified against
//! the KM09G remote; run the `capture` binary first.

pub const STATE_LEN: usize = 18;

/// Lowest and highest temperatures the protocol can carry, in °C.
pub const MIN_TEMP: u8 = 16;
pub const MAX_TEMP: u8 = 31;

/// Carrier frequency in Hz.
pub const CARRIER_HZ: u32 = 38_000;

/// Mark and space durations in µs.
pub mod timing {
    pub const HDR_MARK: u16 = 3400;
    pub const HDR_SPACE: u16 = 1750;
    pub const BIT_MARK: u16 = 450;
    pub const ONE_SPACE: u16 = 1300;
    pub const ZERO_SPACE: u16 = 420;
    pub const RPT_MARK: u16 = 440;
    pub const RPT_SPACE: u16 = 15500;
}

/// Each frame is sent this many times in a row.
pub const REPEATS: usize = 2;

const HEADER: [u8; 5] = [0x23, 0xCB, 0x26, 0x01, 0x00];
const POWER_ON: u8 = 0x20; // byte 5, bit 5
const MODE_COOL: u8 = 0b011 << 3; // byte 6, bits 3..=5
const COOL_BYTE8: u8 = 0x36; // byte 8: wide vane middle (0x30) | cool-specific bits (0x06)
const FAN_AUTO_VANE_AUTO: u8 = 0xC0; // byte 9: FanAuto (bit 7) | VaneBit (bit 6), fan 0, vane 0

/// Full state for "power on, cool, fan auto, vane auto, `celsius`".
pub fn cool_state(celsius: u8) -> [u8; STATE_LEN] {
    let mut s = [0u8; STATE_LEN];
    s[..5].copy_from_slice(&HEADER);
    s[5] = POWER_ON;
    s[6] = MODE_COOL;
    s[7] = celsius.clamp(MIN_TEMP, MAX_TEMP) - MIN_TEMP;
    s[8] = COOL_BYTE8;
    s[9] = FAN_AUTO_VANE_AUTO;
    s[STATE_LEN - 1] = checksum(&s[..STATE_LEN - 1]);
    s
}

pub fn checksum(bytes: &[u8]) -> u8 {
    bytes.iter().fold(0u8, |sum, b| sum.wrapping_add(*b))
}

/// One IR symbol: carrier on (`mark`) or off, for `us` microseconds.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pulse {
    pub mark: bool,
    pub us: u16,
}

const fn mark(us: u16) -> Pulse {
    Pulse { mark: true, us }
}

const fn space(us: u16) -> Pulse {
    Pulse { mark: false, us }
}

/// Number of pulses in one frame: header, 144 bits, footer, each a mark/space pair.
pub const PULSES_PER_FRAME: usize = 2 * (1 + 8 * STATE_LEN + 1);

/// The complete transmission (all repeats) as alternating marks and spaces, LSB first.
pub fn pulses(state: &[u8; STATE_LEN]) -> impl Iterator<Item = Pulse> + '_ {
    let frame = core::iter::once([mark(timing::HDR_MARK), space(timing::HDR_SPACE)])
        .chain(state.iter().flat_map(|&byte| {
            (0..8).map(move |bit| {
                let one = byte >> bit & 1 == 1;
                [mark(timing::BIT_MARK), space(if one { timing::ONE_SPACE } else { timing::ZERO_SPACE })]
            })
        }))
        .chain(core::iter::once([mark(timing::RPT_MARK), space(timing::RPT_SPACE)]))
        .flatten();
    core::iter::repeat_n(frame, REPEATS).flatten()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DecodeError {
    /// The first mark/space pair is not a header.
    NoHeader,
    /// Bit `n` (0-based, LSB first) has a mark or space outside tolerance.
    BadBit(usize),
    /// The frame ended before 144 bits.
    TooShort(usize),
    /// All bits read, but byte 17 is not the sum of bytes 0..17.
    Checksum { expected: u8, got: u8 },
}

/// Within ±35 % of the nominal duration; IR receivers stretch marks and shrink spaces.
fn near(us: u16, nominal: u16) -> bool {
    let (us, nominal) = (us as u32, nominal as u32);
    us * 100 >= nominal * 65 && us * 100 <= nominal * 135
}

/// Decode one frame (header first) from a captured pulse train. Pulses after the 144th bit are ignored.
pub fn decode(pulses: impl IntoIterator<Item = Pulse>) -> Result<[u8; STATE_LEN], DecodeError> {
    let mut it = pulses.into_iter();
    let mut pair = || Some((it.next()?, it.next()?));
    match pair() {
        Some((m, s)) if m.mark && !s.mark && near(m.us, timing::HDR_MARK) && near(s.us, timing::HDR_SPACE) => {}
        _ => return Err(DecodeError::NoHeader),
    }
    let mut state = [0u8; STATE_LEN];
    for n in 0..8 * STATE_LEN {
        let (m, s) = pair().ok_or(DecodeError::TooShort(n))?;
        if !m.mark || s.mark || !near(m.us, timing::BIT_MARK) {
            return Err(DecodeError::BadBit(n));
        }
        if near(s.us, timing::ONE_SPACE) {
            state[n / 8] |= 1 << (n % 8);
        } else if !near(s.us, timing::ZERO_SPACE) {
            return Err(DecodeError::BadBit(n));
        }
    }
    let expected = checksum(&state[..STATE_LEN - 1]);
    match state[STATE_LEN - 1] {
        got if got == expected => Ok(state),
        got => Err(DecodeError::Checksum { expected, got }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decode_round_trips() {
        for t in MIN_TEMP..=MAX_TEMP {
            let s = cool_state(t);
            assert_eq!(decode(pulses(&s)), Ok(s));
        }
    }

    #[test]
    fn decode_tolerates_receiver_distortion() {
        // A typical demodulator lengthens marks by ~100 µs and shortens spaces by the same.
        let s = cool_state(26);
        let skewed = pulses(&s).map(|p| Pulse {
            mark: p.mark,
            us: if p.mark { p.us + 100 } else { p.us - 100 },
        });
        assert_eq!(decode(skewed), Ok(s));
    }

    #[test]
    fn decode_rejects_bad_checksum_and_truncation() {
        let mut s = cool_state(25);
        s[17] ^= 1;
        assert!(matches!(decode(pulses(&s)), Err(DecodeError::Checksum { .. })));
        let s = cool_state(25);
        assert_eq!(decode(pulses(&s).take(40)), Err(DecodeError::TooShort(19)));
        assert_eq!(decode(pulses(&s).skip(2)), Err(DecodeError::NoHeader));
    }

    #[test]
    fn checksum_matches_library_reset_state() {
        // IRremoteESP8266 IRMitsubishiAC::stateReset(), whose checksum the library computes as 0x1F.
        let reset = [0x23, 0xCB, 0x26, 0x01, 0x00, 0x20, 0x08, 0x06, 0x30, 0x45, 0x67, 0, 0, 0, 0, 0, 0];
        assert_eq!(checksum(&reset), 0x1F);
    }

    #[test]
    fn cool_24() {
        let s = cool_state(24);
        assert_eq!(
            s,
            [0x23, 0xCB, 0x26, 0x01, 0x00, 0x20, 0x18, 0x08, 0x36, 0xC0, 0, 0, 0, 0, 0, 0, 0, 0x4B]
        );
    }

    #[test]
    fn temperature_is_clamped_to_protocol_range() {
        assert_eq!(cool_state(10)[7], 0);
        assert_eq!(cool_state(40)[7], 15);
    }

    #[test]
    fn pulse_train_shape() {
        let s = cool_state(25);
        let p: [Pulse; REPEATS * PULSES_PER_FRAME] = core::array::from_fn({
            let mut it = pulses(&s);
            move |_| it.next().unwrap()
        });
        assert!(pulses(&s).nth(REPEATS * PULSES_PER_FRAME).is_none());
        assert!(p.iter().step_by(2).all(|x| x.mark) && p.iter().skip(1).step_by(2).all(|x| !x.mark));
        assert_eq!(p[0], mark(timing::HDR_MARK));
        // First data bit is bit 0 of 0x23, a one.
        assert_eq!(p[3], space(timing::ONE_SPACE));
        // Third bit of 0x23 is a zero.
        assert_eq!(p[7], space(timing::ZERO_SPACE));
        assert_eq!(p[PULSES_PER_FRAME - 1], space(timing::RPT_SPACE));
    }

    #[test]
    fn transmission_takes_about_a_third_of_a_second() {
        let s = cool_state(25);
        let total: u32 = pulses(&s).map(|p| p.us as u32).sum();
        assert!((280_000..360_000).contains(&total), "{total} µs");
    }
}
