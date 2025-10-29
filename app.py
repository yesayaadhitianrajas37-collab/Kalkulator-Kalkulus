from flask import Flask, render_template, request, jsonify
import sympy as sp
import re

app = Flask(__name__)

# ---------- Helpers ----------
def auto_fix_expression(expr: str) -> str:
    """Try to fix common user writes: 2x -> 2*x ; x^2 -> x**2 ; 3sin(x) -> 3*sin(x)."""
    s = expr.strip()
    s = s.replace('^', '**')
    # insert * between number and letter or between number and '('
    s = re.sub(r'(\d)([a-zA-Z(])', r'\1*\2', s)
    # insert * between letter or ) and letter or (
    s = re.sub(r'([a-zA-Z\)])([a-zA-Z(])', r'\1*\2', s)
    return s

def latex(s):
    try:
        return sp.latex(s)
    except Exception:
        return str(s)

def is_linear_in_x(arg, x):
    """Return (True, a) if arg is a*x with constant a (e.g. 2*x, -3*x) or (True,1) if x."""
    try:
        a = sp.simplify(sp.expand(arg / x))
        if a.free_symbols:
            return False, None
        return True, sp.simplify(a)
    except Exception:
        return False, None

# ---------- Step generators ----------
def steps_for_polynomial(expr, x):
    steps = []
    steps.append("Diketahui integran adalah sebuah polinomial atau jumlah suku. Kita pisahkan menjadi tiap suku dan integralkan tiap suku.")
    terms = sp.Add.make_args(sp.expand(expr))
    for t in terms:
        steps.append(f"Integralkan suku \\( {latex(t)} \\): aturan pangkat \\( \\int x^{n}\\,dx = \\tfrac{x^{n+1}}{n+1} + C \\).")
        # show result per term
        try:
            res = sp.integrate(t, x)
            steps.append(f"Hasil untuk suku tersebut: \\( {latex(res)} + C \\).")
        except Exception:
            steps.append(f"SymPy tidak dapat menyelesaikan suku \\( {latex(t)} \\) secara elementer.")
    return steps

def steps_for_power(expr, x):
    # expr like x**n
    steps = []
    n = expr.exp
    steps.append("Fungsi berbentuk pangkat sederhana.")
    steps.append("Gunakan aturan pangkat: \\( \\int x^{n} \\,dx = \\tfrac{x^{n+1}}{n+1} + C \\) selama \\(n \\neq -1\\).")
    steps.append(f"Substitusi \\(n = {latex(n)}\\): \\\\ \\\\ \\( \\int {latex(expr)} \\,dx = {latex(sp.integrate(expr, x))} + C \\).")
    return steps

def steps_for_log_or_reciprocal(expr, x):
    steps = []
    # 1/x -> ln|x|
    if expr == 1/x:
        steps.append("Integran \\(\\frac{1}{x}\\). Gunakan aturan: \\( \\int \\frac{1}{x}\\,dx = \\ln|x| + C \\).")
    elif expr == 1/(x**2+1):
        steps.append("Integran \\(\\frac{1}{x^{2}+1}\\). Gunakan aturan: \\( \\int \\frac{1}{x^{2}+1}\\,dx = \\arctan(x) + C \\).")
    else:
        steps.append("Bentuk rasional sederhana terkait logaritma atau arctan; akan dicoba oleh SymPy.")
    return steps

def steps_for_trig_or_exp(expr, x):
    steps = []
    # detect sin(a*x), cos(a*x), exp(a*x)
    f = expr.func
    arg = None
    if hasattr(expr, 'args') and len(expr.args) >= 1:
        arg = expr.args[0]
    if f == sp.sin or f == sp.cos:
        ok, a = is_linear_in_x(arg, x)
        if ok:
            steps.append(f"Integran trigonometri \\( {latex(expr)} \\). Gunakan substitusi linear \\(u = {latex(arg)}\\) sehingga \\(du = {latex(a)}\\,dx\\).")
            steps.append("Evaluasi integral trigonometrik standar setelah substitusi.")
        else:
            steps.append("Integran trigonometrik umum — gunakan identitas atau substitusi jika sesuai.")
    elif f == sp.exp:
        ok, a = is_linear_in_x(arg, x)
        if ok:
            steps.append(f"Integran eksponensial \\( e^{{{latex(arg)}}} \\). Gunakan substitusi \\(u = {latex(arg)}\\), \\(du = {latex(a)}\\,dx\\).")
        else:
            steps.append("Integran eksponensial non-linear — menggunakan integrator simbolik (SymPy).")
    else:
        steps.append("Bentuk trig/eksponensial — dicoba heuristik substitusi linear / identitas.")
    return steps

def steps_for_partial_fraction(expr, x):
    steps = []
    steps.append("Integran merupakan fungsi rasional (pecahan polinom). Kita lakukan dekomposisi pecahan parsial (partial fractions).")
    try:
        pf = sp.apart(expr, x)
        steps.append(f"Pecahan parsial: \\( {latex(pf)} \\).")
        steps.append("Integralkan tiap suku hasil pecahan parsial menggunakan aturan dasar (logaritma/arsin/arctan/pangkat).")
    except Exception:
        steps.append("Tidak dapat melakukan partial fraction secara langsung — dikembalikan ke integrator simbolik.")
    return steps

def steps_for_integration_by_parts(expr, x):
    steps = []
    # simple case: x * sin(x), x*exp(x), x* cos(x)
    if expr.is_Mul:
        args = expr.args
        # find a factor that's x**n and another that's integrable standard
        poly_factor = None
        other = None
        for a in args:
            if a.has(x) and a.is_Pow and a.base == x:
                poly_factor = a
            elif a == x:
                poly_factor = a
            else:
                other = a
        if poly_factor is not None and other is not None:
            steps.append("Terlihat produk antara polinomial dan fungsi yang mudah diintegralkan — cocok menggunakan integrasi parsial.")
            steps.append("Pilih \\(u =\\) bagian polinomial, \\(dv =\\) bagian lainnya, lalu gunakan formula \\(\\int u\\,dv = uv - \\int v\\,du\\).")
        else:
            steps.append("Bentuk produk ditemukan; jika sesuai akan dicoba integrasi parsial. Jika tidak, fallback ke SymPy.")
    else:
        steps.append("Tidak memenuhi pola integrasi parsial sederhana.")
    return steps

# ---------- Main step orchestrator ----------
def explain_steps(expr, x):
    """Return list of human-language steps (with LaTeX fragments) for expr."""
    expr = sp.simplify(expr)
    steps = []

    # sum of terms (polynomial or additive)
    if expr.is_Add:
        steps += steps_for_polynomial(expr, x)
        return steps

    # pure power x**n
    if expr.is_Pow and expr.base == x:
        steps += steps_for_power(expr, x)
        return steps

    # 1/x or 1/(x^2+1)
    if expr == 1/x or expr == 1/(x**2 + 1):
        steps += steps_for_log_or_reciprocal(expr, x)
        return steps

    # rational function: numerator/denominator polynomials
    try:
        num, den = sp.together(expr).as_numer_denom()
        if den.as_poly(x) and num.as_poly(x):
            # degree test
            if den.as_poly(x).degree() >= 1 and num.as_poly(x).degree() < den.as_poly(x).degree():
                steps += steps_for_partial_fraction(expr, x)
                return steps
    except Exception:
        pass

    # trig or exp
    f = expr.func
    if f in (sp.sin, sp.cos, sp.exp):
        steps += steps_for_trig_or_exp(expr, x)
        return steps

    # product: try integration by parts heuristic
    if expr.is_Mul:
        steps += steps_for_integration_by_parts(expr, x)
        # continue to attempt analytic integrate, if possible

    # default fallback
    steps.append("Bentuk integran tidak cocok dengan heuristik langkah standar yang tersedia.")
    steps.append("Menggunakan integrator simbolik (SymPy) untuk memperoleh antiturunan, lalu menafsirkan hasilnya.")
    return steps

# ---------- Flask endpoints ----------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/integrate', methods=['POST'])
def integrate_route():
    
    from flask import Flask, render_template, request, jsonify
import sympy as sp

app = Flask(__name__)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/integrate', methods=['POST'])
def integrate():
    try:
        data = request.get_json()
        expr_str = data.get('expression', '')
        variable = data.get('variable', 'x')
        lower = data.get('lower')
        upper = data.get('upper')

        x = sp.Symbol(variable)
        expr = sp.sympify(expr_str)

        # Tentukan apakah definite atau tidak
        if lower and upper:
            result = sp.integrate(expr, (x, sp.sympify(lower), sp.sympify(upper)))
            result_latex = sp.latex(result)
            steps = [
                f"Kita ingin menghitung integral tentu dari {sp.latex(expr)} antara {lower} dan {upper}.",
                "Langkah 1: Tentukan fungsi primitif (antiturunan).",
                f"Fungsi primitifnya adalah: $F(x) = {sp.latex(sp.integrate(expr, x))}$",
                "Langkah 2: Substitusikan batas atas dan bawah.",
                f"Hasil: $F({upper}) - F({lower}) = {result_latex}$"
            ]
        else:
            result = sp.integrate(expr, x)
            result_latex = sp.latex(result)
            steps = [
                f"Kita ingin mencari integral tak tentu dari $\\int {sp.latex(expr)} \\,dx$.",
                "Langkah 1: Terapkan aturan integral sesuai jenis fungsi.",
                f"Hasil akhirnya: $\\int {sp.latex(expr)} \\,dx = {result_latex} + C$"
            ]

        return jsonify({
            "input_latex": sp.latex(expr),
            "steps": steps,
            "result_latex": result_latex
        })

    except Exception as e:
        # Kembalikan error sebagai JSON agar tidak bikin crash
        return jsonify({"error": str(e)}), 400

if __name__ == '__main__':
    app.run(debug=True)