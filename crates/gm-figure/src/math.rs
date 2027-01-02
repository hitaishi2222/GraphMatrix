//! Lightweight inline math markup: `$mu m$` → `µm`.
//!
//! shortcut: unicode conversion only (no real Typst layout — no fractions or
//! matrices); replace with a real text shaper if equations grow past symbols,
//! sub/superscripts and simple operators.

/// Render `$...$` math spans to unicode; text outside `$` is kept verbatim.
/// Render an axis tick label: plain strings keep their spacing while
/// superscript/subscript tokens use the lightweight math renderer.
pub fn render_tick_label(input: &str) -> String {
    if input.contains('^') || input.contains('_') || input.contains('\\') || input.contains('$') {
        render_math(&format!("${input}$"))
    } else {
        input.to_string()
    }
}

pub fn render_math(input: &str) -> String {
    if !input.contains('$') {
        return input.to_string();
    }
    let chars: Vec<char> = input.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '$' {
            let end = find_math_end(&chars, i + 1);
            match end {
                Some(close) => {
                    out.push_str(&convert_math(&chars[i + 1..close]));
                    i = close + 1;
                }
                None => {
                    out.push('$');
                    i += 1;
                }
            }
        } else {
            out.push(c);
            i += 1;
        }
    }
    out
}

fn find_math_end(chars: &[char], start: usize) -> Option<usize> {
    let mut i = start;
    while i < chars.len() {
        if chars[i] == '$' && (i == start || chars[i - 1] != '\\') {
            return Some(i);
        }
        i += 1;
    }
    None
}

fn convert_math(chars: &[char]) -> String {
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match c {
            '\\' => {
                let (word, next) = read_word(chars, i + 1);
                if word.is_empty() {
                    let (symbol, next) = read_single_symbol(chars, i + 1);
                    out.push(symbol);
                    i = next;
                } else if matches!(word.as_str(), "text" | "mathrm" | "operatorname" | "unit") {
                    let (group, next) = read_group(chars, next);
                    out.extend(group);
                    i = next;
                } else {
                    match symbol_word(&word) {
                        Some(symbol) => out.push_str(symbol),
                        None => out.push_str(&word),
                    }
                    i = next;
                }
            }
            '"' => {
                let mut j = i + 1;
                while j < chars.len() && chars[j] != '"' {
                    out.push(chars[j]);
                    j += 1;
                }
                i = if j < chars.len() { j + 1 } else { j };
            }
            '^' | '_' => {
                let superscript = c == '^';
                let (group, next) = read_group(chars, i + 1);
                let converted = convert_math(&group);
                for ch in converted.chars() {
                    let mapped = if superscript {
                        superscript_char(ch)
                    } else {
                        subscript_char(ch)
                    };
                    out.push(mapped.unwrap_or(ch));
                }
                i = next;
            }
            '{' | '}' | ' ' | '\t' | '\n' => {
                i += 1;
            }
            '<' if chars.get(i + 1) == Some(&'=') => {
                out.push('≤');
                i += 2;
            }
            '>' if chars.get(i + 1) == Some(&'=') => {
                out.push('≥');
                i += 2;
            }
            '!' if chars.get(i + 1) == Some(&'=') => {
                out.push('≠');
                i += 2;
            }
            '-' if chars.get(i + 1) == Some(&'>') => {
                out.push('→');
                i += 2;
            }
            '<' if chars.get(i + 1) == Some(&'-') => {
                out.push('←');
                i += 2;
            }
            c if c.is_alphabetic() => {
                let (word, next) = read_word(chars, i);
                match symbol_word(&word) {
                    Some(symbol) => out.push_str(symbol),
                    None => out.push_str(&word),
                }
                i = next;
            }
            '-' => {
                out.push('−');
                i += 1;
            }
            other => {
                out.push(other);
                i += 1;
            }
        }
    }
    out
}

fn read_word(chars: &[char], start: usize) -> (String, usize) {
    let mut word = String::new();
    let mut i = start;
    while i < chars.len() && chars[i].is_alphabetic() {
        word.push(chars[i]);
        i += 1;
    }
    (word, i)
}

fn read_single_symbol(chars: &[char], start: usize) -> (char, usize) {
    let Some(ch) = chars.get(start).copied() else {
        return (' ', start);
    };
    let mapped = match ch {
        ',' | ';' | ':' | '!' | ' ' => ' ',
        '\\' => ' ',
        _ => symbol_word(&ch.to_string())
            .and_then(|s| s.chars().next())
            .unwrap_or(ch),
    };
    (mapped, start + 1)
}

/// Read a script/group argument: `{...}` or a single command/char.
fn read_group(chars: &[char], start: usize) -> (Vec<char>, usize) {
    let mut i = start;
    while i < chars.len() && chars[i].is_whitespace() {
        i += 1;
    }
    if i >= chars.len() {
        return (Vec::new(), i);
    }
    if chars[i] == '{' {
        let mut depth = 0usize;
        let mut group = Vec::new();
        while i < chars.len() {
            match chars[i] {
                '{' => {
                    depth += 1;
                    if depth > 1 {
                        group.push('{');
                    }
                }
                '}' => {
                    depth = depth.saturating_sub(1);
                    if depth == 0 {
                        return (group, i + 1);
                    }
                    group.push('}');
                }
                other => group.push(other),
            }
            i += 1;
        }
        return (group, i);
    }
    if chars[i] == '\\' {
        let (word, next) = read_word(chars, i + 1);
        if word.is_empty() {
            let mut group = vec![chars[i]];
            if let Some(&next_ch) = chars.get(i + 1) {
                group.push(next_ch);
            }
            return (group, (i + 2).min(chars.len()));
        }
        let mut group = Vec::new();
        group.push('\\');
        group.extend(word.chars());
        return (group, next);
    }
    (vec![chars[i]], i + 1)
}

fn symbol_word(word: &str) -> Option<&'static str> {
    Some(match word {
        "alpha" => "α",
        "beta" => "β",
        "gamma" => "γ",
        "delta" => "δ",
        "epsilon" | "varepsilon" => "ε",
        "zeta" => "ζ",
        "eta" => "η",
        "theta" | "vartheta" => "θ",
        "iota" => "ι",
        "kappa" => "κ",
        "lambda" => "λ",
        "mu" => "μ",
        "nu" => "ν",
        "xi" => "ξ",
        "omicron" => "ο",
        "pi" | "varpi" => "π",
        "rho" | "varrho" => "ρ",
        "sigma" | "varsigma" => "σ",
        "tau" => "τ",
        "upsilon" => "υ",
        "phi" | "varphi" => "φ",
        "chi" => "χ",
        "psi" => "ψ",
        "omega" => "ω",
        "Gamma" => "Γ",
        "Delta" => "Δ",
        "Theta" => "Θ",
        "Lambda" => "Λ",
        "Xi" => "Ξ",
        "Pi" => "Π",
        "Sigma" => "Σ",
        "Upsilon" => "Υ",
        "Phi" => "Φ",
        "Psi" => "Ψ",
        "Omega" | "ohm" => "Ω",
        "times" => "×",
        "div" => "÷",
        "pm" => "±",
        "mp" => "∓",
        "approx" => "≈",
        "neq" | "ne" => "≠",
        "leq" | "le" => "≤",
        "geq" | "ge" => "≥",
        "ll" => "≪",
        "gg" => "≫",
        "cdot" => "·",
        "infty" | "inf" => "∞",
        "partial" => "∂",
        "nabla" => "∇",
        "sum" => "∑",
        "prod" => "∏",
        "int" => "∫",
        "sqrt" => "√",
        "degree" | "deg" => "°",
        "angstrom" | "AA" => "Å",
        "micro" => "µ",
        "rightarrow" | "to" => "→",
        "leftarrow" | "gets" => "←",
        "propto" => "∝",
        "sim" => "∼",
        "prime" => "′",
        "ell" => "ℓ",
        _ => return None,
    })
}

fn superscript_char(c: char) -> Option<char> {
    Some(match c {
        '0' => '⁰',
        '1' => '¹',
        '2' => '²',
        '3' => '³',
        '4' => '⁴',
        '5' => '⁵',
        '6' => '⁶',
        '7' => '⁷',
        '8' => '⁸',
        '9' => '⁹',
        '+' => '⁺',
        '-' | '−' => '⁻',
        '=' => '⁼',
        '(' => '⁽',
        ')' => '⁾',
        'a' => 'ᵃ',
        'b' => 'ᵇ',
        'c' => 'ᶜ',
        'd' => 'ᵈ',
        'e' => 'ᵉ',
        'f' => 'ᶠ',
        'g' => 'ᵍ',
        'h' => 'ʰ',
        'i' => 'ⁱ',
        'j' => 'ʲ',
        'k' => 'ᵏ',
        'l' => 'ˡ',
        'm' => 'ᵐ',
        'n' => 'ⁿ',
        'o' => 'ᵒ',
        'p' => 'ᵖ',
        'r' => 'ʳ',
        's' => 'ˢ',
        't' => 'ᵗ',
        'u' => 'ᵘ',
        'v' => 'ᵛ',
        'w' => 'ʷ',
        'x' => 'ˣ',
        'y' => 'ʸ',
        'z' => 'ᶻ',
        _ => return None,
    })
}

fn subscript_char(c: char) -> Option<char> {
    Some(match c {
        '0' => '₀',
        '1' => '₁',
        '2' => '₂',
        '3' => '₃',
        '4' => '₄',
        '5' => '₅',
        '6' => '₆',
        '7' => '₇',
        '8' => '₈',
        '9' => '₉',
        '+' => '₊',
        '-' | '−' => '₋',
        '=' => '₌',
        '(' => '₍',
        ')' => '₎',
        'a' => 'ₐ',
        'e' => 'ₑ',
        'h' => 'ₕ',
        'i' => 'ᵢ',
        'j' => 'ⱼ',
        'k' => 'ₖ',
        'l' => 'ₗ',
        'm' => 'ₘ',
        'n' => 'ₙ',
        'o' => 'ₒ',
        'p' => 'ₚ',
        'r' => 'ᵣ',
        's' => 'ₛ',
        't' => 'ₜ',
        'u' => 'ᵤ',
        'v' => 'ᵥ',
        'x' => 'ₓ',
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn typst_greek_and_units() {
        assert_eq!(render_math("$mu m$"), "μm");
        assert_eq!(render_math("$\\mu m$"), "μm");
        assert_eq!(render_math("Concentration ($mu$M)"), "Concentration (μM)");
        assert_eq!(render_math("$Omega$ cm$^{-1}$"), "Ω cm⁻¹");
    }

    #[test]
    fn scripts_and_plain_text() {
        assert_eq!(render_math("$alpha^2 + beta_1$"), "α²+β₁");
        assert_eq!(render_math("$x^{10}$"), "x¹⁰");
        assert_eq!(render_math("Time (s)"), "Time (s)");
        assert_eq!(render_math("$10^{3}$"), "10³");
    }
}
