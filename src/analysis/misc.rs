use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*};

fn s(x: impl ToString) -> String { x.to_string() }

/// Approximate power of a t test (noncentral-t normal approximation, Abramowitz & Stegun 26.7.10).
pub fn t_power(n: f64, effect: f64, sigma: f64, alpha: f64, two_sample: bool, alt: Alt) -> f64 {
    let (df, se) = if two_sample { (2.0 * (n - 1.0), sigma * (2.0 / n).sqrt()) } else { (n - 1.0, sigma / n.sqrt()) };
    if df < 1.0 { return f64::NAN; }
    let d = effect.abs() / se;
    let cdf_nct = |t: f64| norm_cdf((t * (1.0 - 1.0 / (4.0 * df)) - d) / (1.0 + t * t / (2.0 * df)).sqrt());
    match alt {
        Alt::TwoSided => { let tc = t_ppf(1.0 - alpha / 2.0, df); 1.0 - cdf_nct(tc) + cdf_nct(-tc) }
        _ => { let tc = t_ppf(1.0 - alpha, df); 1.0 - cdf_nct(tc) }
    }
}

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    let mut out = vec![];
    match kind {
        ColumnStats => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            need(!x.is_empty(), "The column has no numeric data.")?;
            let v = match p.stat {
                ColStat::Mean => mean(&x), ColStat::Sum => sum(&x), ColStat::Min => x.iter().cloned().fold(f64::INFINITY, f64::min),
                ColStat::Max => x.iter().cloned().fold(f64::NEG_INFINITY, f64::max), ColStat::Median => median(&x), ColStat::StDev => sd(&x),
                ColStat::Count => x.len() as f64, ColStat::SSQ => x.iter().map(|v| v * v).sum(),
            };
            out.push(Block::Heading("Column Statistics".into()));
            out.push(Block::Stats(vec![(format!("{} of {}", p.stat.name(), ws.col_label(c)), f4(v))]));
        }
        MovingAverage | ExpSmooth => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            need(x.len() >= 4, "Need at least 4 observations.")?;
            let nm = ws.col_label(c);
            let n = x.len();
            let mut smooth = vec![f64::NAN; n];
            let mut fc = vec![f64::NAN; n]; // one-step-ahead forecasts
            let title;
            if kind == MovingAverage {
                let w = p.window.clamp(2, n - 1);
                title = format!("Moving Average (length {w}) of {nm}");
                for i in 0..n {
                    if i + 1 >= w { smooth[i] = mean(&x[i + 1 - w..=i]); }
                    if i + 1 < n && i + 1 >= w { fc[i + 1] = smooth[i]; }
                }
                if p.flag1 { // centered
                    let mut cm = vec![f64::NAN; n];
                    for i in 0..n { if i >= w / 2 && i + (w - 1) / 2 < n && i + 1 >= (w + 1) / 2 { let lo = i - w / 2; let hi = lo + w - 1; if hi < n { cm[i] = mean(&x[lo..=hi]); } } }
                    smooth = cm;
                }
            } else {
                let a = p.alpha.clamp(0.01, 1.0);
                title = format!("Single Exponential Smoothing (α = {a}) of {nm}");
                let mut l = x[0];
                smooth[0] = l;
                for i in 1..n { fc[i] = l; l = a * x[i] + (1.0 - a) * l; smooth[i] = l; }
            }
            let errs: Vec<(f64, f64)> = (0..n).filter(|&i| !fc[i].is_nan()).map(|i| (x[i], fc[i])).collect();
            if !errs.is_empty() {
                let k = errs.len() as f64;
                let nz: Vec<f64> = errs.iter().filter(|(a, _)| *a != 0.0).map(|(a, f)| ((a - f) / a).abs()).collect();
                let mape = if nz.is_empty() { f64::NAN } else { nz.iter().sum::<f64>() / nz.len() as f64 * 100.0 };
                let mad = errs.iter().map(|(a, f)| (a - f).abs()).sum::<f64>() / k;
                let msd = errs.iter().map(|(a, f)| (a - f).powi(2)).sum::<f64>() / k;
                out.push(Block::Heading(title.clone()));
                out.push(table(&["Accuracy measure", "Value"], vec![vec!["MAPE".into(), if mape.is_nan() { "*".into() } else { format!("{:.3}", mape) }], vec!["MAD".into(), f4(mad)], vec!["MSD".into(), f4(msd)]]));
                if kind == ExpSmooth { out.push(Block::Stats(vec![("Next-period forecast".into(), f4(smooth[n - 1]))])); }
            }
            let mut sp = PlotSpec::new(&title, "Index", &nm);
            sp.items.push(Item::Line { name: "Actual".into(), pts: x.iter().enumerate().map(|(i, v)| [i as f64 + 1.0, *v]).collect(), tone: Tone::Series(0), dashed: false, width: 1.8 });
            sp.items.push(Item::Points { name: "Actual".into(), pts: x.iter().enumerate().map(|(i, v)| [i as f64 + 1.0, *v]).collect(), tone: Tone::Series(0), radius: 3.0 });
            sp.items.push(Item::Line { name: "Smoothed".into(), pts: smooth.iter().enumerate().filter(|(_, v)| !v.is_nan()).map(|(i, v)| [i as f64 + 1.0, *v]).collect(), tone: Tone::Danger, dashed: false, width: 2.8 });
            sp.legend = true;
            out.push(Block::Plot(sp));
        }
        Acf => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            let n = x.len();
            need(n >= 6, "Need at least 6 observations.")?;
            let m = mean(&x);
            let denom: f64 = x.iter().map(|v| (v - m).powi(2)).sum();
            let maxlag = p.lags.clamp(1, n - 2).min(n / 2 + 5);
            let r: Vec<f64> = (1..=maxlag).map(|k| (0..n - k).map(|i| (x[i] - m) * (x[i + k] - m)).sum::<f64>() / denom).collect();
            let bound = |k: usize| norm_ppf(0.975) * (1.0 + 2.0 * r[..k - 1].iter().map(|v| v * v).sum::<f64>()).sqrt() / (n as f64).sqrt();
            let nm = ws.col_label(c);
            let mut rows = vec![];
            let mut q = 0.0;
            for k in 1..=maxlag {
                q += r[k - 1].powi(2) / (n - k) as f64;
                let lbq = n as f64 * (n as f64 + 2.0) * q;
                rows.push(vec![s(k), f4(r[k - 1]), f4(r[k - 1] / ((1.0 + 2.0 * r[..k - 1].iter().map(|v| v * v).sum::<f64>()) / n as f64).sqrt()), f4(lbq)]);
            }
            out.push(Block::Heading(format!("Autocorrelation Function: {nm}")));
            out.push(table(&["Lag", "ACF", "T", "LBQ"], rows));
            let mut sp = PlotSpec::new(&format!("Autocorrelation Function for {nm} (95% limits)"), "Lag", "Autocorrelation");
            for k in 1..=maxlag {
                let sig = r[k - 1].abs() > bound(k);
                sp.items.push(Item::Bars { name: "".into(), bars: vec![(k as f64, r[k - 1], 0.25)], tone: if sig { Tone::Danger } else { Tone::Series(0) } });
            }
            sp.items.push(Item::Line { name: "Upper limit".into(), pts: (1..=maxlag).map(|k| [k as f64, bound(k)]).collect(), tone: Tone::Muted, dashed: true, width: 1.5 });
            sp.items.push(Item::Line { name: "Lower limit".into(), pts: (1..=maxlag).map(|k| [k as f64, -bound(k)]).collect(), tone: Tone::Muted, dashed: true, width: 1.5 });
            sp.items.push(Item::HLine { name: "".into(), y: 0.0, tone: Tone::Muted, dashed: false });
            out.push(Block::Plot(sp));
        }
        SampleSize => {
            let alpha = 1.0 - p.conf / 100.0;
            let two = p.flag1;
            let label = if two { "2-Sample t" } else { "1-Sample t" };
            need(p.sigma > 0.0 && p.effect != 0.0, "Standard deviation must be positive and the difference non-zero.")?;
            let alt = p.alt;
            out.push(Block::Heading(format!("Power and Sample Size: {label} Test")));
            out.push(Block::Note("Powers are computed with a noncentral-t normal approximation (accurate to about ±0.5%).".into()));
            out.push(Block::Text(format!("Difference = {}   StDev = {}   α = {}   Alternative: {}", f4(p.effect), f4(p.sigma), fa(alpha), alt.label())));
            if p.ss_mode == 0 {
                need(p.power > 0.0 && p.power < 1.0, "Target power must be between 0 and 1.")?;
                let mut n = 2.0;
                while n < 100000.0 && t_power(n, p.effect, p.sigma, alpha, two, alt) < p.power { n += 1.0; }
                let ach = t_power(n, p.effect, p.sigma, alpha, two, alt);
                out.push(table(&["Difference", "Sample Size (per group)", "Target Power", "Actual Power"], vec![vec![f4(p.effect), f4(n), f4(p.power), format!("{:.4}", ach)]]));
            } else {
                need(p.nsample >= 2.0, "Sample size must be at least 2.")?;
                out.push(table(&["Difference", "Sample Size (per group)", "Power"], vec![vec![f4(p.effect), f4(p.nsample), format!("{:.4}", t_power(p.nsample, p.effect, p.sigma, alpha, two, alt))]]));
            }
            let mut sp = PlotSpec::new("Power Curve", "Sample size (per group)", "Power");
            let pts: Vec<[f64; 2]> = (2..=(if p.ss_mode == 0 { 150 } else { (p.nsample * 3.0) as usize + 10 })).map(|n| [n as f64, t_power(n as f64, p.effect, p.sigma, alpha, two, alt)]).collect();
            sp.items.push(Item::Line { name: "Power".into(), pts, tone: Tone::Series(0), dashed: false, width: 2.5 });
            sp.items.push(Item::HLine { name: "Target power".into(), y: p.power, tone: Tone::Danger, dashed: true });
            sp.legend = true;
            out.push(Block::Plot(sp));
        }
        _ => return Err("Unsupported".into()),
    }
    Ok(out)
}
