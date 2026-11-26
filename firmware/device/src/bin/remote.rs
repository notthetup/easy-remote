//! The remote: wake on a press, step the setpoint, send it, listen briefly, sleep.

#![no_std]
#![no_main]

use easy_remote_core::{
    mitsubishi::cool_state,
    setpoint::{LIMITS, Press},
};
use easy_remote_device::{RMT_CLOCK, encode, ir_tx_config};
use esp_backtrace as _;
use esp_hal::{
    gpio::{Event, Input, InputConfig, Level, Output, OutputConfig, WakeupConfig},
    rmt::{Channel, Rmt, TxChannelCreator, Tx},
    rtc_cntl::{
        SocResetReason,
        sleep::{LowPower, RtcSleepConfig},
    },
    system::reset_reason,
    time::{Duration, Instant},
    Blocking,
};

esp_bootloader_esp_idf::esp_app_desc!();

/// Survives deep sleep; zeroed on power-up, which `LIMITS.sanitise` and the reset check handle.
#[esp_hal::ram(unstable(rtc_fast, persistent))]
static mut SETPOINT: u8 = 0;

/// How long to stay awake after the last activity, for quick follow-up presses.
const LISTEN: Duration = Duration::from_millis(1500);
/// Ignore further edges on a switch for this long after a press.
const DEBOUNCE: Duration = Duration::from_millis(40);
const BLINK: Duration = Duration::from_millis(120);

/// Edge detection on the two active-low switches. A held switch counts once.
struct Buttons<'d> {
    pins: [(Input<'d>, Press); 2],
    was_down: [bool; 2],
    quiet_until: [Instant; 2],
}

impl<'d> Buttons<'d> {
    fn new(warmer: Input<'d>, cooler: Input<'d>) -> Self {
        let was_down = [warmer.is_low(), cooler.is_low()];
        let now = Instant::now();
        Self { pins: [(warmer, Press::Warmer), (cooler, Press::Cooler)], was_down, quiet_until: [now; 2] }
    }

    fn poll(&mut self) -> Option<Press> {
        let now = Instant::now();
        for i in 0..2 {
            let down = self.pins[i].0.is_low();
            if down == self.was_down[i] || now < self.quiet_until[i] {
                continue;
            }
            self.was_down[i] = down;
            self.quiet_until[i] = now + DEBOUNCE;
            if down {
                return Some(self.pins[i].1);
            }
        }
        None
    }

    fn released(&self) -> bool {
        self.pins.iter().all(|(pin, _)| pin.is_high())
    }

    /// Arm both switches as deep-sleep wake sources (low level, low-power path).
    fn arm_wakeup(&mut self) {
        for (pin, _) in &mut self.pins {
            pin.apply_wakeup_config(&WakeupConfig::default().with_low_power_path(true)).unwrap();
            pin.listen(Event::LowLevel);
        }
    }
}

struct Remote<'d> {
    celsius: u8,
    /// A press since the last transmission that could not move the setpoint.
    blocked: bool,
    /// The setpoint changed (or was re-requested) since the last transmission.
    dirty: bool,
    buttons: Buttons<'d>,
    led: Output<'d>,
    tx: Option<Channel<'d, Blocking, Tx>>,
}

impl Remote<'_> {
    fn apply(&mut self, press: Press) {
        let step = LIMITS.step(self.celsius, press);
        self.celsius = step.celsius;
        self.blocked |= step.blocked;
        self.dirty = true;
        unsafe { SETPOINT = step.celsius };
    }

    fn poll(&mut self) {
        if let Some(press) = self.buttons.poll() {
            self.apply(press);
        }
    }

    /// Wait while still handling presses.
    fn pause(&mut self, d: Duration) {
        let end = Instant::now() + d;
        while Instant::now() < end {
            self.poll();
        }
    }

    fn transmit(&mut self) {
        self.dirty = false;
        let codes = encode(&cool_state(self.celsius));
        self.led.set_high();
        let mut tr = self.tx.take().unwrap().transmit(&codes).map_err(|(e, _)| e).unwrap();
        while !tr.poll() {
            self.poll();
        }
        self.tx = Some(tr.wait().map_err(|(e, _)| e).unwrap());
        self.led.set_low();
    }

    fn double_blink(&mut self) {
        for _ in 0..2 {
            self.pause(BLINK);
            self.led.set_high();
            self.pause(BLINK);
            self.led.set_low();
        }
    }

    /// Transmit until no press arrives for `LISTEN` and both switches are up.
    fn run(&mut self) {
        let mut idle_since = Instant::now();
        loop {
            if self.dirty {
                self.transmit();
                if self.blocked && !self.dirty {
                    self.blocked = false;
                    self.double_blink();
                }
                idle_since = Instant::now();
            } else if idle_since.elapsed() > LISTEN && self.buttons.released() {
                return;
            } else {
                self.poll();
            }
        }
    }
}

#[esp_hal::main]
fn main() -> ! {
    let p = esp_hal::init(esp_hal::Config::default());

    // The switches have external pull-ups, which also hold them high through deep sleep.
    let warmer = Input::new(p.GPIO1, InputConfig::default());
    let cooler = Input::new(p.GPIO2, InputConfig::default());
    // A short tap may be over before we get here, so ask which pad ended the sleep.
    let woken_by = if warmer.caused_wakeup() {
        Some(Press::Warmer)
    } else if cooler.caused_wakeup() {
        Some(Press::Cooler)
    } else {
        None
    };
    let from_sleep = reset_reason() == Some(SocResetReason::CoreDeepSleep);

    let tx = Rmt::new(p.RMT, RMT_CLOCK)
        .unwrap()
        .channel0
        .configure_tx(&ir_tx_config())
        .unwrap()
        .with_pin(p.GPIO21);

    let mut remote = Remote {
        // Anything other than a deep-sleep wake (power-up, reflash, brown-out) starts from the default.
        celsius: if from_sleep { LIMITS.sanitise(unsafe { SETPOINT }) } else { LIMITS.default },
        blocked: false,
        dirty: false,
        buttons: Buttons::new(warmer, cooler),
        led: Output::new(p.GPIO22, Level::Low, OutputConfig::default()),
        tx: Some(tx),
    };
    unsafe { SETPOINT = remote.celsius };

    match woken_by {
        Some(press) if from_sleep => remote.apply(press),
        // First boot: one blink to show it is alive, no IR.
        _ => {
            remote.led.set_high();
            remote.pause(BLINK);
            remote.led.set_low();
        }
    }
    remote.run();

    remote.buttons.arm_wakeup();
    LowPower::new(p.LPWR).sleep_deep(RtcSleepConfig::deep())
}
