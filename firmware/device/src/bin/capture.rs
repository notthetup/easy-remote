//! Bring-up tool: print every frame the IR receiver sees, raw and decoded.
//!
//! Flash with `cargo run --release --bin capture`, point the original remote at the
//! board and press a button. Compare the decoded bytes with `mitsubishi::cool_state`.

#![no_std]
#![no_main]

use easy_remote_core::mitsubishi::{Pulse, decode};
use easy_remote_device::{RMT_CLOCK, ir_rx_config};
use esp_backtrace as _;
use esp_hal::{
    delay::Delay,
    gpio::{Level, Output, OutputConfig},
    rmt::{PulseCode, Rmt, RxChannelCreator},
};
use esp_println::{print, println};

esp_bootloader_esp_idf::esp_app_desc!();

#[esp_hal::main]
fn main() -> ! {
    let p = esp_hal::init(esp_hal::Config::default());

    let _rx_power = Output::new(p.GPIO23, Level::High, OutputConfig::default());
    Delay::new().delay_millis(50);

    let mut rx = Rmt::new(p.RMT, RMT_CLOCK)
        .unwrap()
        .channel2
        .configure_rx(&ir_rx_config())
        .unwrap()
        .with_pin(p.GPIO16);

    println!("capture: waiting for IR frames");
    let mut buf = [PulseCode::default(); 256];
    loop {
        buf.fill(PulseCode::default());
        let tr = rx.receive(&mut buf).map_err(|(e, _)| e).unwrap();
        let n = match tr.wait() {
            Ok((n, ch)) => {
                rx = ch;
                n
            }
            Err((e, ch)) => {
                rx = ch;
                println!("rx error: {:?}", e);
                continue;
            }
        };

        // The receiver output is active low: low = carrier present = mark.
        let pulses = buf[..n.min(buf.len())]
            .iter()
            .flat_map(|c| [(c.level1(), c.length1()), (c.level2(), c.length2())])
            .take_while(|&(_, len)| len > 0)
            .map(|(level, us)| Pulse { mark: level == Level::Low, us });

        print!("raw ({} codes):", n);
        for p in pulses.clone() {
            print!(" {}{}", if p.mark { '+' } else { '-' }, p.us);
        }
        println!();
        match decode(pulses) {
            Ok(state) => println!("decoded: {:02X?}", state),
            Err(e) => println!("not a Mitsubishi 144-bit frame: {:?}", e),
        }
    }
}
