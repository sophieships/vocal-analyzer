// Radix-2 FFT of interleaved complex pairs. The large anti-alias transform
// and the small per-frame filterbank transforms both reuse their input.
function transform(data: Float64Array, inverse: boolean) {
  const n = data.length;
  for (let i = 2, j = 0; i < n; i += 2) {
    let bit = n >> 1;
    while (j & bit) {
      j ^= bit;
      bit >>= 1;
    }
    j |= bit;
    if (i < j) {
      const real = data[i],
        imag = data[i + 1];
      data[i] = data[j];
      data[i + 1] = data[j + 1];
      data[j] = real;
      data[j + 1] = imag;
    }
  }
  for (let size = 4; size <= n; size *= 2) {
    const step = ((inverse ? 4 : -4) * Math.PI) / size;
    const cos = Math.cos(step),
      sin = Math.sin(step);
    for (let base = 0; base < n; base += size) {
      let wr = 1,
        wi = 0;
      for (let i = 0; i < size / 2; i += 2) {
        const a = base + i,
          b = a + size / 2;
        const re = data[b] * wr - data[b + 1] * wi;
        const im = data[b + 1] * wr + data[b] * wi;
        data[b] = data[a] - re;
        data[b + 1] = data[a + 1] - im;
        data[a] += re;
        data[a + 1] += im;
        const prev = wr;
        wr = wr * cos - wi * sin;
        wi = wi * cos + prev * sin;
      }
    }
  }
}

// A real transform fits in one buffer. The even and odd samples are
// transformed as a complex pair, then separated via conjugate symmetry.
// DC and Nyquist occupy the first pair, followed by real/imaginary bins.
function separate(data: Float64Array, inverse: boolean) {
  const dc = data[0] + data[1],
    nyquist = data[0] - data[1];
  data[0] = dc;
  data[1] = nyquist;
  const n = data.length;
  for (let i = 2; i <= n / 2; i += 2) {
    const j = n - i;
    const angle = (Math.PI * i) / n;
    const wr = -Math.sin(angle),
      wi = (inverse ? 1 : -1) * Math.cos(angle);
    const er = data[i] + data[j],
      ei = data[i + 1] - data[j + 1];
    const dr = data[i] - data[j],
      di = data[i + 1] + data[j + 1];
    const or = wr * dr - wi * di,
      oi = wr * di + wi * dr;
    const scale = inverse ? 1 : 0.5;
    data[i] = (er + or) * scale;
    data[i + 1] = (ei + oi) * scale;
    data[j] = (er - or) * scale;
    data[j + 1] = (oi - ei) * scale;
  }
}

export function spectrum(data: Float64Array) {
  transform(data, false);
  separate(data, false);
}

export function inverseSpectrum(data: Float64Array) {
  separate(data, true);
  transform(data, true);
  for (let i = 0; i < data.length; i++) data[i] /= data.length;
}
