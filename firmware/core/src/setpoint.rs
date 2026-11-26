//! The temperature the remote believes the aircon is set to.

/// Allowed range and the value used after a full power loss, in °C.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limits {
    pub min: u8,
    pub max: u8,
    pub default: u8,
}

/// The parent-set limits. Change and reflash to adjust.
pub const LIMITS: Limits = Limits { min: 23, max: 28, default: 25 };

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Press {
    Warmer,
    Cooler,
}

/// Result of a press: the new setpoint, and whether the press was blocked by a limit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Step {
    pub celsius: u8,
    pub blocked: bool,
}

impl Limits {
    /// Bring a stored value back into range, e.g. after the limits were changed and reflashed.
    pub fn sanitise(&self, celsius: u8) -> u8 {
        celsius.clamp(self.min, self.max)
    }

    pub fn step(&self, celsius: u8, press: Press) -> Step {
        let current = self.sanitise(celsius);
        let wanted = match press {
            Press::Warmer => current.saturating_add(1),
            Press::Cooler => current.saturating_sub(1),
        };
        let next = self.sanitise(wanted);
        Step { celsius: next, blocked: next != wanted }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn steps_within_range() {
        assert_eq!(LIMITS.step(25, Press::Warmer), Step { celsius: 26, blocked: false });
        assert_eq!(LIMITS.step(25, Press::Cooler), Step { celsius: 24, blocked: false });
    }

    #[test]
    fn blocks_at_limits() {
        assert_eq!(LIMITS.step(28, Press::Warmer), Step { celsius: 28, blocked: true });
        assert_eq!(LIMITS.step(23, Press::Cooler), Step { celsius: 23, blocked: true });
    }

    #[test]
    fn reaching_a_limit_is_not_blocked() {
        assert_eq!(LIMITS.step(27, Press::Warmer), Step { celsius: 28, blocked: false });
    }

    #[test]
    fn out_of_range_values_are_pulled_in() {
        assert_eq!(LIMITS.sanitise(0), 23);
        assert_eq!(LIMITS.sanitise(31), 28);
        assert_eq!(LIMITS.step(30, Press::Cooler), Step { celsius: 27, blocked: false });
    }
}
