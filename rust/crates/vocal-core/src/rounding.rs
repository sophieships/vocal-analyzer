//! Python's and NumPy's roundings, which differ.
//!
//! Python's `round(x, n)` on a `float` rounds the exact binary value of `x` to `n`
//! decimals, ties to even, through a correctly rounded decimal conversion:
//! `round(2.675, 2) == 2.67`, because 2.675 is stored as 2.67499999... NumPy's
//! `np.round(x, n)`, which an `np.float64` operand's `__round__` calls, scales by `10**n`,
//! rounds half to even and divides back: `round(np.float64(2.675), 2) == 2.68`. Every
//! rounding in the live path (`src/vocal_analyzer/realtime/`) has a Python `float` operand,
//! so it is `python_round` or `round_to_int`.

use crate::InvalidArgument;

/// Above this many digits CPython returns `x` unchanged (`NDIGITS_MAX` in
/// `floatobject.c`).
const PYTHON_NDIGITS_MAX: u32 = 323;

/// Python's `round(x, ndigits)` on a `float`, for `ndigits >= 0`: NaN and infinities round
/// to themselves, and the sign of a result that rounds to zero is kept (`round(-0.04, 1)`
/// is `-0.0`).
///
/// # Panics
/// Only if Rust's fixed-precision formatter emits a decimal its own float parser rejects.
pub fn python_round(x: f64, ndigits: u32) -> f64 {
    if !x.is_finite() || ndigits > PYTHON_NDIGITS_MAX {
        return x;
    }
    // Rust's fixed-precision formatting is exact and breaks ties to even, as CPython's
    // `_Py_dg_dtoa` mode 3 does; parsing the decimal back is correctly rounded, as
    // `_Py_dg_strtod` is.
    let decimal = format!("{x:.*}", ndigits as usize);
    let Ok(rounded) = decimal.parse() else {
        unreachable!("fixed precision formatting of a finite f64 produces a decimal literal");
    };
    rounded
}

/// Python's `round(x)` on a `float` (and `np.float64.__round__()` with no digits), which
/// returns an integer, ties to even.
///
/// # Errors
/// Rejects non-finite inputs and rounded values outside `i64`.
pub fn round_to_int(x: f64) -> Result<i64, InvalidArgument> {
    if x.is_nan() {
        return Err(InvalidArgument("cannot convert float NaN to integer"));
    }
    if x.is_infinite() {
        return Err(InvalidArgument("cannot convert float infinity to integer"));
    }
    let rounded = x.round_ties_even();
    // 2**63 is exactly representable; every float below it in magnitude fits an i64.
    if rounded.abs() >= 9_223_372_036_854_775_808.0 {
        return Err(InvalidArgument(
            "rounded value does not fit a 64-bit integer",
        ));
    }
    Ok(rounded as i64)
}

/// NumPy's `np.round(x, decimals)` on a float64 (also `np.float64.__round__(decimals)`):
/// `rint(x * 10**decimals) / 10**decimals`, or `rint(x / 10**-decimals) * 10**-decimals`
/// for negative `decimals`, with the power of ten built as `PyArray_Round` builds it.
pub fn numpy_round(x: f64, decimals: i32) -> f64 {
    let factor = power_of_ten(decimals.unsigned_abs());
    if decimals >= 0 {
        (x * factor).round_ties_even() / factor
    } else {
        (x / factor).round_ties_even() * factor
    }
}

/// `power_of_ten` in NumPy's `calculation.c`: a table up to 1e8, then repeated `*= 10`.
fn power_of_ten(exponent: u32) -> f64 {
    const TABLE: [f64; 9] = [1e0, 1e1, 1e2, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8];
    if let Some(&power) = TABLE.get(exponent as usize) {
        return power;
    }
    let mut power = 1e9;
    for _ in 9..exponent {
        power *= 10.0;
    }
    power
}
