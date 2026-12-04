import importlib
import itertools
import math
from datetime import date
import streamlit as st

st.set_page_config(page_title="Simulatore Portafoglio", page_icon="📊", layout="wide")
st.title("📊 Simulatore di diversificazione del portafoglio")
st.caption("Simulazione goal-based con Monte Carlo. Le ipotesi sono modificabili e non sono previsioni di mercato o consulenza finanziaria.")

# Barra di caricamento, solo al primo caricamento della sessione. Lo slot esiste sempre per non spostare gli elementi sotto.
slot_barra=st.empty()
primo_avvio="app_caricata" not in st.session_state

def avanzamento(percentuale, testo):
    if primo_avvio: slot_barra.progress(percentuale, text=f"{testo} ({percentuale}%)")

# Le librerie pesanti si importano qui, dopo i primi elementi a video: a freddo possono richiedere decine di secondi.
LIBRERIE=[("numpy",5),("pandas",15),("pyarrow",45),("altair",55)]
slot_attesa=st.empty()
if primo_avvio:
    # Il cronometro avanza anche mentre la barra e ferma su un import: l'app non e bloccata.
    with slot_attesa, st.spinner("Attendere: il primo avvio può richiedere fino a un minuto.", show_time=True):
        for libreria,percentuale in LIBRERIE:
            avanzamento(percentuale, f"Caricamento libreria {libreria}")
            importlib.import_module(libreria)
    slot_attesa.empty()
import numpy as np
import pandas as pd
import altair as alt

ASSET = {
    "Liquidita": {"return": 0.025, "vol": 0.005},
    "Titoli di Stato": {"return": 0.040, "vol": 0.070},
    "Obbligazioni globali": {"return": 0.035, "vol": 0.060},
    "Azionario globale": {"return": 0.070, "vol": 0.160},
    "Azioni singole": {"return": 0.075, "vol": 0.250},
    "Oro": {"return": 0.040, "vol": 0.150},
}
NAMES = list(ASSET)
CORR = np.array([
    [1.00, 0.10, 0.10, 0.00, 0.00, 0.00],
    [0.10, 1.00, 0.70, 0.10, 0.10, 0.05],
    [0.10, 0.70, 1.00, 0.20, 0.20, 0.05],
    [0.00, 0.10, 0.20, 1.00, 0.80, 0.05],
    [0.00, 0.10, 0.20, 0.80, 1.00, 0.05],
    [0.00, 0.05, 0.05, 0.05, 0.05, 1.00],
])
PRESET = {
    "Prudente": [25, 30, 20, 20, 0, 5],
    "Bilanciato": [15, 15, 10, 50, 5, 5],
    "Crescita": [10, 5, 5, 65, 10, 5],
    "Attuale semplificato": [33.33, 0, 0, 0, 66.67, 0],
}

def months_between(d1, d2):
    return max(1, (d2.year-d1.year)*12 + d2.month-d1.month)

def required_return(pv, pmt, fv, months):
    def final_value(r):
        rm = (1+r)**(1/12)-1
        return pv+pmt*months if abs(rm)<1e-12 else pv*(1+rm)**months+pmt*((1+rm)**months-1)/rm
    lo, hi = -0.99, 1.0
    if final_value(hi) < fv: return float("nan")
    for _ in range(120):
        mid=(lo+hi)/2
        if final_value(mid)<fv: lo=mid
        else: hi=mid
    return (lo+hi)/2

def portfolio_stats(w):
    w=np.array(w, dtype=float)
    r=np.array([ASSET[n]["return"] for n in NAMES])
    v=np.array([ASSET[n]["vol"] for n in NAMES])
    cov=np.outer(v,v)*CORR
    return float(w@r), float(math.sqrt(w@cov@w))

@st.cache_data(max_entries=50, show_spinner=False)
def simulate(pv, pmt, months, er, vol, n, seed=42, keep_paths=False):
    rng=np.random.default_rng(seed)
    sigma=vol/math.sqrt(12)
    mu=math.log1p(er)/12-0.5*sigma**2
    z=rng.normal(size=(n, months))
    returns=np.exp(mu+sigma*z)-1
    wealth=np.full(n, float(pv))
    snapshots=[]
    for m in range(months):
        wealth=wealth*(1+returns[:,m])+pmt
        if keep_paths and ((m+1)%12==0 or m==months-1):
            snapshots.append((m+1, np.percentile(wealth,10), np.median(wealth), np.percentile(wealth,90)))
    return wealth, snapshots

def eur(x): return f"€ {x:,.0f}".replace(",", ".")

# Guardrail per strategia: limiti (min %, max %) sul portafoglio totale, liquidita inclusa.
GRUPPI = {
    "Azionario totale": ["Azionario globale", "Azioni singole"],
    "Azionario globale": ["Azionario globale"],
    "Azioni singole": ["Azioni singole"],
    "Bond": ["Titoli di Stato", "Obbligazioni globali"],
    "Oro": ["Oro"],
}
GUARDRAIL = {
    "Prudente": {"Azionario totale": (0, 35), "Azioni singole": (0, 5), "Bond": (30, 100), "Oro": (0, 10)},
    "Bilanciato": {"Azionario totale": (40, 65), "Azioni singole": (0, 10), "Bond": (15, 100), "Oro": (0, 10)},
    "Crescita": {"Azionario totale": (65, 85), "Azioni singole": (0, 15), "Azionario globale": (50, 100), "Bond": (5, 100)},
    "Attuale semplificato": {},
}
# Liquidita minima in euro richiesta dalla strategia (si usa il massimo con quella della sidebar).
GUARDRAIL_LIQ = {"Prudente": 6000.0, "Bilanciato": 6000.0, "Crescita": 6000.0, "Attuale semplificato": 0.0}

def weight_keys_for(preset, cash_min_pct):
    # Le chiavi includono preset e liquidita minima: cambiandoli i pesi tornano ai default della strategia.
    return [f"w{j}_{preset}_{cash_min_pct:.4f}" for j in range(len(NAMES))]

def totali_gruppi(w_pct):
    """Somma dei pesi (%) per gruppo; w_pct ha shape (..., len(NAMES))."""
    w_pct=np.asarray(w_pct, dtype=float)
    return {g: w_pct[..., [NAMES.index(a) for a in assets]].sum(axis=-1) for g, assets in GRUPPI.items()}

def violazioni(w_pct, preset, tol=1e-6):
    tot=totali_gruppi(w_pct)
    out=[]
    for g,(lo,hi) in GUARDRAIL[preset].items():
        if tot[g] < lo-tol: out.append(f"{g} {tot[g]:.1f}% < minimo {lo}%")
        if tot[g] > hi+tol: out.append(f"{g} {tot[g]:.1f}% > massimo {hi}%")
    return out

def genera_allocazioni(preset, cash_min_pct, n_alloc, seed=7):
    """Allocazioni casuali generate direttamente dentro i guardrail, piu i punti sui limiti.

    La liquidita e una variabile come le altre: va dal minimo richiesto al massimo compatibile con i minimi degli altri gruppi.
    Restituisce (pesi in % con shape (n, len(NAMES)), messaggio di errore o None).
    """
    g=GUARDRAIL[preset]
    loE,hiE=g.get("Azionario totale",(0,100)); loG,hiG=g.get("Azionario globale",(0,100))
    loS,hiS=g.get("Azioni singole",(0,100)); loB,hiB=g.get("Bond",(0,100)); loO,hiO=g.get("Oro",(0,100))
    e_lo=max(loE, loG+loS)
    c_lo=cash_min_pct; c_hi=100.0-e_lo-loB-loO
    if c_lo > c_hi+1e-9:
        return None, (f"Con liquidità minima al {c_lo:.1f}% resta il {100-c_lo:.1f}% da investire, ma la strategia '{preset}' richiede "
                      f"almeno {e_lo:.0f}% di azionario e {loB+loO:.0f}% tra bond e oro. Riduci la liquidità minima o scegli un'altra strategia.")

    def costruisci(uC, uE, uO, uS, t):
        # Gruppo per gruppo, ogni quota e scelta dentro l'intervallo ancora ammesso dai vincoli.
        C=c_lo+uC*(c_hi-c_lo)
        rem=100.0-C
        e_hi=np.minimum(min(hiE, hiG+hiS), rem-loB-loO)
        E=e_lo+uE*(e_hi-e_lo)
        o_lo=np.maximum(loO, rem-E-hiB); o_hi=np.minimum(hiO, rem-E-loB)
        O=o_lo+uO*(o_hi-o_lo)
        B=rem-E-O
        s_lo=np.maximum(loS, E-hiG); s_hi=np.minimum(hiS, E-loG)
        S=s_lo+uS*(s_hi-s_lo)
        w=np.zeros((len(E), len(NAMES)))
        w[:,0]=C
        w[:,NAMES.index("Titoli di Stato")]=B*t
        w[:,NAMES.index("Obbligazioni globali")]=B*(1-t)
        w[:,NAMES.index("Azionario globale")]=E-S
        w[:,NAMES.index("Azioni singole")]=S
        w[:,NAMES.index("Oro")]=O
        ok=(e_lo<=e_hi+1e-9)&(o_lo<=o_hi+1e-9)&(s_lo<=s_hi+1e-9)&(w>=-1e-9).all(axis=1)
        return np.clip(w[ok],0,None)

    rng=np.random.default_rng(seed)
    casuali=costruisci(*rng.uniform(size=(5,n_alloc)))
    # Punti sui limiti dei vincoli: l'ottimo si trova spesso su un bordo (es. azionario al massimo consentito).
    grid=np.array(list(itertools.product([0,0.5,1],[0,0.5,1],[0,1],[0,0.5,1],[0,0.5,1]))).T
    w=np.vstack([casuali, costruisci(*grid)])
    w=w[[not violazioni(x, preset) for x in w]]
    w=np.unique(np.round(w,6), axis=0)
    # L'arrotondamento non deve portare la liquidita sotto il minimo (il campo di input lo rifiuterebbe).
    w[:,0]=np.maximum(w[:,0], c_lo)
    if len(w)==0:
        return None, f"Nessuna allocazione rispetta i vincoli della strategia '{preset}' con la liquidità attuale."
    return w, None

def stats_matrix(w_pct):
    r=np.array([ASSET[a]["return"] for a in NAMES])
    v=np.array([ASSET[a]["vol"] for a in NAMES])
    cov=np.outer(v,v)*CORR
    wf=np.asarray(w_pct)/100
    return wf@r, np.sqrt(np.einsum("ij,jk,ik->i", wf, cov, wf))

def simula_probabilita(pv, pmt, fv, months, er, vol, n, seed, dtype=np.float64, chunk=100):
    """Monte Carlo vettoriale per molte allocazioni con gli stessi numeri casuali (common random numbers).

    Con seed=42 e n=simulazioni usa le stesse estrazioni di simulate(): il portafoglio attuale ha la stessa probabilita della sezione 3.
    """
    zt=np.ascontiguousarray(np.random.default_rng(seed).normal(size=(n, months)).T, dtype=dtype)
    sigma=np.asarray(vol, dtype=float)/math.sqrt(12)
    mu=(np.log1p(np.asarray(er, dtype=float))/12-0.5*sigma**2).astype(dtype)
    sigma=sigma.astype(dtype)
    prob=np.empty(len(er)); p10=np.empty(len(er)); med=np.empty(len(er))
    for s in range(0, len(er), chunk):
        mu_c=mu[s:s+chunk,None]; sg_c=sigma[s:s+chunk,None]
        wealth=np.full((len(mu_c), n), pv, dtype=dtype)
        for m in range(months):
            wealth=wealth*np.exp(mu_c+sg_c*zt[m])+pmt
        prob[s:s+chunk]=(wealth>=fv).mean(axis=1)
        p10[s:s+chunk]=np.percentile(wealth,10,axis=1)
        med[s:s+chunk]=np.median(wealth,axis=1)
    return prob, p10, med

@st.cache_data(max_entries=20, show_spinner="Generazione e simulazione delle allocazioni...")
def ottimizza(preset, pv, pmt, fv, months, cash_min_pct, n_alloc, n_screen, n_verify, tol_pp, target_pct, margin_pp=2.0, max_finalisti=120):
    """1) genera allocazioni dentro i guardrail; 2) screening Monte Carlo di tutte; 3) verifica delle finaliste con tutte le simulazioni.

    Obiettivo: massima probabilita di raggiungere l'obiettivo e, tra le allocazioni entro tol_pp dal massimo, la minima volatilita.
    """
    w, errore = genera_allocazioni(preset, cash_min_pct, n_alloc)
    if errore: return {"errore": errore}
    er, vol = stats_matrix(w)
    p_screen,_,_ = simula_probabilita(pv, pmt, fv, months, er, vol, n_screen, seed=7, dtype=np.float32)

    # Finaliste: le piu probabili e, tra quelle vicine al massimo (o al target), le meno volatili.
    soglia=p_screen.max()-(tol_pp+margin_pp)/100
    idx=set(np.argsort(-p_screen)[:max_finalisti//4].tolist())
    vicine=np.flatnonzero(p_screen>=soglia)
    idx|=set(vicine[np.argsort(vol[vicine])][:max_finalisti//2].tolist())
    if target_pct is not None:
        sopra=np.flatnonzero(p_screen>=(target_pct-margin_pp)/100)
        idx|=set(sopra[np.argsort(vol[sopra])][:max_finalisti//4].tolist())
    idx=np.array(sorted(idx))
    prob,p10,med = simula_probabilita(pv, pmt, fv, months, er[idx], vol[idx], n_verify, seed=42)

    fin=pd.DataFrame(w[idx], columns=NAMES)
    fin["Rendimento atteso"]=er[idx]; fin["Volatilità"]=vol[idx]
    fin["Probabilità obiettivo"]=prob; fin["P10"]=p10; fin["Mediana"]=med
    proposte={}
    p_max=float(prob.max())
    ok=fin[fin["Probabilità obiettivo"]>=p_max-tol_pp/100]
    proposte["Massima probabilità, rischio minimo"]=int(ok["Volatilità"].idxmin())
    if target_pct is not None:
        ok_t=fin[fin["Probabilità obiettivo"]>=target_pct/100]
        if not ok_t.empty: proposte[f"Rischio minimo per probabilità ≥ {target_pct:.0f}%"]=int(ok_t["Volatilità"].idxmin())
    screen=pd.DataFrame({"Volatilità":vol*100, "Probabilità":p_screen*100})
    return {"errore": None, "finaliste": fin, "proposte": proposte, "screen": screen, "n_valide": len(w), "p_max": p_max}

@st.cache_data(max_entries=50)
def analisi_leve(pv, pmt, fv, months, er, vol, n, target_pct, max_extra_months=240):
    """Effetto sulla probabilita di modificare gli input dell'obiettivo, a parita di portafoglio.

    Con scenari fissi la ricchezza finale e lineare in capitale e versamento: W = pv*G + pmt*H,
    con G = prodotto dei fattori di crescita e H = somma dei fattori dopo ogni versamento.
    Gli scenari base sono quelli di simulate() (seed 42), quindi la probabilita di partenza coincide con la sezione 3;
    i mesi aggiuntivi usano estrazioni indipendenti accodate, cosi il rinvio allunga gli stessi percorsi.
    """
    sigma=vol/math.sqrt(12)
    mu=math.log1p(er)/12-0.5*sigma**2
    z=np.random.default_rng(42).normal(size=(n, months))
    G=np.ones(n); H=np.zeros(n)
    for m in range(months):
        g=np.exp(mu+sigma*z[:,m]); G*=g; H=H*g+1
    q=target_pct/100

    def prob(pv_, pmt_, fv_, G_=G, H_=H): return float(np.mean(pv_*G_+pmt_*H_>=fv_))

    # Rinvio: estende gli stessi percorsi mese per mese.
    z_ext=np.random.default_rng(43).normal(size=(n, max_extra_months))
    Ge,He=G.copy(),H.copy()
    prob_rinvio=[]; GH_anni={}
    for k in range(1, max_extra_months+1):
        g=np.exp(mu+sigma*z_ext[:,k-1]); Ge*=g; He=He*g+1
        prob_rinvio.append(prob(pv,pmt,fv,Ge,He))
        if k%12==0 and k<=36: GH_anni[k//12]=(Ge.copy(),He.copy())

    rows=[]
    def riga(leva, modifica, nuovo, p, extra):
        rows.append({"Leva":leva,"Modifica":modifica,"Nuovo valore":nuovo,"Probabilità":p,"Versamenti aggiuntivi":extra})
    base=prob(pv,pmt,fv)
    for anni in (1,2,3):
        Ga,Ha=GH_anni[anni]
        riga("Rinvia l'obiettivo", f"+{anni} ann{'o' if anni==1 else 'i'}", f"{(months+12*anni)/12:.1f} anni", prob(pv,pmt,fv,Ga,Ha), pmt*12*anni)
    for extra in (100,250,500):
        riga("Aumenta il versamento mensile", f"+{eur(extra)}/mese", f"{eur(pmt+extra)}/mese", prob(pv,pmt+extra,fv), extra*months)
    for extra in (5000,10000):
        riga("Aumenta il capitale iniziale", f"+{eur(extra)}", eur(pv+extra), prob(pv+extra,pmt,fv), float(extra))
    for perc in (10,20):
        riga("Riduci l'obiettivo", f"-{perc}%", eur(fv*(1-perc/100)), prob(pv,pmt,fv*(1-perc/100)), 0.0)
    Ga,Ha=GH_anni[1]
    riga("Combinata", f"+1 anno e +{eur(100)}/mese", f"{(months+12)/12:.1f} anni, {eur(pmt+100)}/mese", prob(pv,pmt+100,fv,Ga,Ha), pmt*12+100*(months+12))
    tab=pd.DataFrame(rows)
    tab["Variazione"]=tab["Probabilità"]-base
    tab["pp ogni 1.000 € versati"]=np.where(tab["Versamenti aggiuntivi"]>0, tab["Variazione"]*100/(tab["Versamenti aggiuntivi"].where(tab["Versamenti aggiuntivi"]>0)/1000), np.nan)

    # Quanto serve, una leva alla volta, per arrivare alla probabilita target (quantili esatti sugli scenari).
    pmt_need=float(np.quantile((fv-pv*G)/H, q))
    pv_need=float(np.quantile((fv-pmt*H)/G, q))
    fv_max=float(np.quantile(pv*G+pmt*H, 1-q))
    ok=np.flatnonzero(np.array(prob_rinvio)>=q)
    mesi_rinvio=int(ok[0])+1 if len(ok) else None
    return {"base":base, "tabella":tab, "pmt_need":pmt_need, "pv_need":pv_need, "fv_max":fv_max,
            "mesi_rinvio":mesi_rinvio, "max_extra_months":max_extra_months}

# ---------------- Piano multi-obiettivo (sezione 7) ----------------
# Allocazioni candidate per i "secchi" del piano: stesso ordine delle asset class di ASSET (come PRESET).
ALLOCAZIONI_SECCHI = {
    "Liquidità": [100, 0, 0, 0, 0, 0],
    "Breve termine": [40, 35, 25, 0, 0, 0],
    "Prudente": PRESET["Prudente"],
    "Bilanciato": PRESET["Bilanciato"],
    "Crescita": PRESET["Crescita"],
    "Azionario": [0, 0, 0, 85, 10, 5],
}
NOMI_SECCHI = list(ALLOCAZIONI_SECCHI)
TIPI_OBIETTIVO = ["Rendita annua", "Rendita da rendimento", "Spesa una tantum", "Traguardo di capitale"]
TIPI_RENDITA = ("Rendita annua", "Rendita da rendimento")
# Seed proprio del piano: non tocca le estrazioni con seed 42 condivise dalle sezioni 3, 5 e 6.
SEED_PIANO = 44

def rendimenti_asset(n, months, seed=SEED_PIANO):
    """Rendimenti mensili semplici per asset class, correlati secondo CORR (lognormali, un array (n, asset) per mese).

    Servono estrazioni per singola asset class perche secchi con allocazioni diverse condividono gli stessi mercati.
    Le estrazioni sono sequenziali per mese: chi si ferma prima vede gli stessi primi mesi di chi prosegue.
    """
    r=np.array([ASSET[a]["return"] for a in NAMES]); v=np.array([ASSET[a]["vol"] for a in NAMES])
    s=v/math.sqrt(12); mu=np.log1p(r)/12-0.5*s**2
    L=np.linalg.cholesky(CORR)
    rng=np.random.default_rng(seed)
    for _ in range(months):
        yield np.exp(mu+s*(rng.standard_normal((n, len(NAMES)))@L.T))-1

def flussi_obiettivi(spese, months):
    """Matrice (obiettivi, mesi) dei prelievi a fine mese.

    spese = ((importo mensile, mese inizio, mese fine, preserva capitale), ...), mesi da 1.
    """
    C=np.zeros((len(spese), months))
    for j,(importo,ma,mb,_) in enumerate(spese):
        C[j, ma-1:mb]=importo
    return C

@st.cache_data(max_entries=20, show_spinner="Calcolo del capitale da accantonare per ogni obiettivo...")
def capitale_richiesto(spese, prob, n, seed=SEED_PIANO):
    """Capitale iniziale che ogni obiettivo di spesa richiede, per ogni allocazione candidata, con probabilita prob[j].

    Su scenari fissi un secchio finanziato solo all'inizio paga tutti i prelievi se pv >= S = somma_s c_s/G_s
    (G_s = crescita cumulata fino al mese s): il capitale richiesto e il quantile esatto di questa somma, non una ricerca.
    Rendita da rendimento (capitale preservato): alla fine il secchio vale G_T*(pv - S), che e >= pv se e solo se
    G_T > 1 e pv >= G_T*S/(G_T-1); anche qui il capitale richiesto e un quantile esatto (infinito se G_T <= 1 troppo spesso).
    Restituisce una matrice (obiettivi, allocazioni) in euro.
    """
    months=max(s[2] for s in spese)
    C=flussi_obiettivi(spese, months)
    W=np.array(list(ALLOCAZIONI_SECCHI.values()), dtype=float).T/100
    G=np.ones((n, W.shape[1])); R=np.zeros((n, len(spese), W.shape[1])); G_fine=np.ones((n, len(spese), W.shape[1]))
    for m,ra in enumerate(rendimenti_asset(n, months, seed)):
        G*=1+ra@W
        R+=C[None,:,m,None]/G[:,None,:]
        for j,s in enumerate(spese):
            if s[2]==m+1: G_fine[:,j,:]=G
    preserva=np.array([bool(s[3]) for s in spese])
    if preserva.any():
        with np.errstate(divide="ignore", invalid="ignore"):
            Rp=np.where(G_fine>1, G_fine*R/(G_fine-1), np.inf)
        # Valore finito molto grande al posto di inf, perche l'interpolazione del quantile tra due inf da NaN.
        R=np.where(preserva[None,:,None], np.minimum(Rp, 1e18), R)
    req=np.array([[np.quantile(R[:,j,k], prob[j]) for k in range(W.shape[1])] for j in range(len(spese))])
    return np.where(req>=1e17, np.inf, req)

@st.cache_data(max_entries=20, show_spinner="Simulazione del piano multi-obiettivo...")
def simula_piano(spese, pv_secchi, w_secchi, emergenza, pv_crescita, mensile, w_crescita, traguardi, months, n, seed=SEED_PIANO):
    """Simula il piano a secchi per ogni allocazione candidata del portafoglio di crescita (stessi scenari per tutte).

    - Ogni obiettivo di spesa ha un secchio (capitale pv_secchi[j], allocazione w_secchi[j] in %) da cui escono i suoi prelievi;
      se il secchio non basta, il resto si preleva dal portafoglio di crescita. Alla fine dell'obiettivo il residuo passa alla crescita.
    - Il fondo di emergenza e tutto in liquidita e non si tocca. I versamenti mensili vanno al portafoglio di crescita.
    - Un prelievo fallisce se neanche la crescita lo copre; i traguardi si verificano sul patrimonio totale dopo i prelievi del mese.
    - Rendita da rendimento: a fine rendita si verifica che il secchio valga almeno il capitale iniziale (capitale preservato),
      prima che il residuo passi alla crescita. La preservazione non entra nella probabilita di raggiungere tutti gli obiettivi.
    Con pv_secchi tutti a zero ed emergenza zero si ottiene il portafoglio unico (tutti i prelievi dalla crescita).
    """
    J=len(spese); K=len(w_crescita)
    C=flussi_obiettivi(spese, months) if J else np.zeros((0, months))
    fine=[s[2] for s in spese]; preserva=[bool(s[3]) for s in spese]
    Wd=(np.array(w_secchi, dtype=float).T/100) if J else np.zeros((len(NAMES),0))
    Wg=np.array(w_crescita, dtype=float).T/100
    d=np.tile(np.array(pv_secchi, dtype=float), (n,1)) if J else np.zeros((n,0))
    g=np.full((n,K), float(pv_crescita)); e=np.full(n, float(emergenza))
    coperto=np.ones((n,J), dtype=bool); pagato=np.ones((n,K,J), dtype=bool); preservato=np.ones((n,J), dtype=bool)
    ok_trag=np.zeros((n,K,len(traguardi)), dtype=bool)
    trag_p10=np.zeros((K,len(traguardi))); trag_med=np.zeros((K,len(traguardi)))
    trag_mese={}
    for i,(mese,_) in enumerate(traguardi): trag_mese.setdefault(mese,[]).append(i)
    anni=[]; p10=[]; med=[]; p90=[]; medie_s=[]; medie_g=[]
    for m,ra in enumerate(rendimenti_asset(n, months, seed)):
        d*=1+ra@Wd; g*=1+ra@Wg; e*=1+ra[:,0]
        g+=mensile
        if J:
            d-=C[:,m]
            mancante=np.maximum(-d, 0.0); d=np.maximum(d, 0.0)
            coperto&=mancante<=1e-9
            g-=mancante.sum(axis=1)[:,None]
            pagato&=~((g<-1e-9)[:,:,None]&(mancante>1e-9)[:,None,:])
            g=np.maximum(g, 0.0)
            for j in range(J):
                if fine[j]==m+1:
                    if preserva[j]: preservato[:,j]=d[:,j]>=pv_secchi[j]*(1-1e-9)
                    g+=d[:,j,None]; d[:,j]=0.0
        totale=g+d.sum(axis=1)[:,None]+e[:,None]
        for i in trag_mese.get(m+1, []):
            ok_trag[:,:,i]=totale>=traguardi[i][1]
            trag_p10[:,i]=np.percentile(totale,10,axis=0); trag_med[:,i]=np.median(totale,axis=0)
        if (m+1)%12==0 or m==months-1:
            anni.append((m+1)/12)
            p10.append(np.percentile(totale,10,axis=0)); med.append(np.median(totale,axis=0)); p90.append(np.percentile(totale,90,axis=0))
            # Valori medi (non mediani) per secchio: la loro somma e il patrimonio medio, quindi si possono impilare.
            medie_s.append(np.concatenate([[e.mean()], d.mean(axis=0)])); medie_g.append(g.mean(axis=0))
    tutti=pagato.all(axis=2)&ok_trag.all(axis=2)
    return {"coperto":coperto.mean(axis=0), "preservato":preservato.mean(axis=0), "coperto_preservato":(coperto&preservato).mean(axis=0), "pagato":pagato.mean(axis=0), "traguardi":ok_trag.mean(axis=0), "tutti":tutti.mean(axis=0),
            "anni":np.array(anni), "p10":np.array(p10), "mediana":np.array(med), "p90":np.array(p90),
            "medie_secchi":np.array(medie_s), "medie_crescita":np.array(medie_g),
            "trag_p10":trag_p10, "trag_mediana":trag_med}

def aggiungi_anni(d, anni):
    try: return d.replace(year=d.year+anni)
    except ValueError: return d.replace(year=d.year+anni, day=28)

def applica_pesi(keys, values):
    for key,val in zip(keys,values):
        st.session_state[key]=float(val)

def applica_finalista(keys, pesi_righe):
    click=st.session_state.get("applica_finalista")
    if click is None: return
    applica_pesi(keys, pesi_righe[click["row"]])
    st.toast(f"Finalista n. {click['row']+1} applicata al portafoglio.", icon=":material/check:")

with st.sidebar:
    st.header("1. Il tuo obiettivo")
    capitale=st.number_input("Capitale attuale (€)", min_value=0.0, value=30000.0, step=1000.0)
    mensile=st.number_input("Versamento mensile (€)", min_value=0.0, value=500.0, step=50.0)
    obiettivo=st.number_input("Capitale obiettivo (€)", min_value=1.0, value=200000.0, step=5000.0)
    data_inizio=st.date_input("Data iniziale", value=date(2026,11,30))
    data_obiettivo=st.date_input("Data obiettivo", value=date(2041,11,30))
    # Default via session_state: l'ottimizzatore puo alzarla al minimo richiesto dalla strategia.
    st.session_state.setdefault("liquidita_min", 8000.0)
    liquidita_min=st.number_input("Liquidità minima da mantenere (€)", min_value=0.0, step=500.0, key="liquidita_min")
    simulazioni=st.select_slider("Numero simulazioni", options=[1000,2500,5000,10000,20000], value=10000)

months=months_between(data_inizio,data_obiettivo)
req=required_return(capitale,mensile,obiettivo,months)

c1,c2,c3,c4=st.columns(4)
c1.metric("Orizzonte", f"{months/12:.1f} anni")
c2.metric("Rendimento richiesto", "N/D" if np.isnan(req) else f"{req:.2%}")
c3.metric("Capitale versato", eur(capitale+mensile*months))
c4.metric("Obiettivo", eur(obiettivo))

st.header("2. Costruisci il portafoglio")
preset=st.selectbox("Parti da una strategia", list(PRESET), index=1)
base=PRESET[preset]
# La liquidita minima della sidebar (in euro) diventa il peso minimo della liquidita.
liquidita_min_pct = min(100.0, (liquidita_min / capitale * 100.0) if capitale > 0 else 0.0)
st.caption(f"Liquidità minima: {liquidita_min_pct:.2f}% del capitale ({eur(liquidita_min)} su {eur(capitale)}).")

# Default dal preset: liquidita del preset (almeno il minimo), le altre asset class
# mantengono le proporzioni del preset sul capitale residuo.
cash_default = max(float(base[0]), liquidita_min_pct)
non_cash_base = np.array(base[1:], dtype=float)
remaining_pct = max(0.0, 100.0 - cash_default)
if non_cash_base.sum() > 0:
    non_cash_default = non_cash_base / non_cash_base.sum() * remaining_pct
else:
    non_cash_default = np.zeros(len(non_cash_base))
defaults=[cash_default]+non_cash_default.tolist()

cols=st.columns(3)
weights=[]
# Default via session_state (non value=) cosi l'ottimizzatore puo sovrascrivere i pesi da callback.
weight_keys=weight_keys_for(preset, liquidita_min_pct)
for j,name in enumerate(NAMES):
    st.session_state.setdefault(weight_keys[j], float(defaults[j]))
    with cols[j%3]:
        weights.append(st.number_input(f"{name} (%)", min_value=liquidita_min_pct if j==0 else 0.0, max_value=100.0, step=1.0, key=weight_keys[j],
                                       help="Non può scendere sotto la liquidità minima impostata nella sidebar." if j==0 else None))

total=sum(weights)
residuo = 100.0 - total

# Mostra sempre quanto manca (o eccede) rispetto al 100%, senza bloccare subito
r1, r2 = st.columns(2)
with r1:
    st.metric("Allocazione totale", f"{total:.2f}%")
with r2:
    st.metric("Percentuale da riallocare", f"{residuo:+.2f}%")

if residuo > 0.01:
    st.warning(f"Hai ancora {residuo:.2f}% da allocare. Puoi distribuirlo tra le asset class qui sopra.")
elif residuo < -0.01:
    st.error(f"Hai allocato {-residuo:.2f}% in eccesso. Riduci una o più asset class per tornare al 100%.")
else:
    st.success("Allocazione completa: 100%.")

# Suggerimento goal-based: combina strategia scelta, orizzonte e rendimento richiesto.
# E' un'indicazione educativa, non una raccomandazione di investimento.
years = months / 12
if preset == "Crescita":
    focus = "azionario globale"
    rationale = "La strategia Crescita privilegia la componente azionaria. Per diversificare, il peso principale viene suggerito sull'azionario globale e solo una quota secondaria sulle azioni singole."
elif preset == "Bilanciato":
    focus = "azionario globale + obbligazioni"
    rationale = "La strategia Bilanciata distribuisce il rischio tra crescita azionaria e componente obbligazionaria."
elif preset == "Prudente":
    focus = "Titoli di Stato + obbligazioni globali"
    rationale = "La strategia Prudente privilegia stabilità e contenimento delle oscillazioni rispetto alla crescita del capitale."
else:
    focus = "diversificazione dell'attuale concentrazione"
    rationale = "Il portafoglio attuale semplificato è concentrato sulle azioni singole; una maggiore diversificazione può ridurre il rischio specifico del singolo titolo."

if years >= 10:
    horizon_note = f"L'orizzonte è lungo ({years:.1f} anni), quindi la componente orientata alla crescita può avere più spazio, se coerente con la tua tolleranza alle perdite."
elif years >= 5:
    horizon_note = f"L'orizzonte è medio ({years:.1f} anni): conviene mantenere un equilibrio tra crescita e stabilità."
else:
    horizon_note = f"L'orizzonte è breve ({years:.1f} anni): un'elevata esposizione azionaria aumenta il rischio di dover utilizzare il capitale durante una fase negativa."

if np.isnan(req):
    goal_note = "Con i parametri inseriti il rendimento richiesto non è disponibile nel range del modello."
elif req > 0.07:
    goal_note = f"L'obiettivo richiede circa {req:.2%} annuo: è un target impegnativo. Aumentare il rischio non garantisce di raggiungerlo; valuta anche orizzonte, versamenti o obiettivo."
elif req > 0.04:
    goal_note = f"L'obiettivo richiede circa {req:.2%} annuo: la strategia dovrebbe includere una componente di crescita significativa."
else:
    goal_note = f"L'obiettivo richiede circa {req:.2%} annuo: non è necessario inseguire automaticamente una maggiore esposizione al rischio."

st.info(f"💡 Suggerimento per '{preset}': focus su {focus}. {rationale} {horizon_note} {goal_note}")

# La simulazione richiede pesi che sommino a 100%. Finché l'utente sta riallocando,
# normalizziamo temporaneamente i pesi per poter continuare a mostrare i risultati.
if total <= 0:
    slot_barra.empty()
    st.stop()
avanzamento(65, "Simulazione del portafoglio")
w=np.array(weights)/total
er,vol=portfolio_stats(w)
terminal,snapshots=simulate(capitale,mensile,months,er,vol,simulazioni,keep_paths=True)
prob=float(np.mean(terminal>=obiettivo))
p10=float(np.percentile(terminal,10)); med=float(np.median(terminal)); p90=float(np.percentile(terminal,90))

st.header("3. Risultato della simulazione")
a,b,c,d=st.columns(4)
a.metric("Rendimento atteso ipotizzato", f"{er:.2%}")
b.metric("Volatilità stimata", f"{vol:.2%}")
c.metric("Probabilità di raggiungere l'obiettivo", f"{prob:.1%}")
d.metric("Patrimonio mediano finale", eur(med))

summary=pd.DataFrame({"Scenario":["P10 - sfavorevole","Mediana","P90 - favorevole"],"Patrimonio finale":[p10,med,p90]})
st.bar_chart(summary.set_index("Scenario"))

path_df=pd.DataFrame(snapshots,columns=["Mese","P10","Mediana","P90"])
path_df["Anno"]=path_df["Mese"]/12
st.subheader("Evoluzione possibile del patrimonio")
st.line_chart(path_df.set_index("Anno")[["P10","Mediana","P90"]])

st.header("4. Confronta le strategie")
avanzamento(75, "Confronto delle strategie")
rows=[]
for idx,(name,pcts) in enumerate(PRESET.items()):
    pw=np.array(pcts)/100
    per,pvol=portfolio_stats(pw)
    out,_=simulate(capitale,mensile,months,per,pvol,min(simulazioni,10000),seed=100+idx)
    rows.append({"Strategia":name,"Rendimento atteso":per,"Volatilità":pvol,"Probabilità obiettivo":np.mean(out>=obiettivo),"P10":np.percentile(out,10),"Mediana":np.median(out),"P90":np.percentile(out,90)})
comp=pd.DataFrame(rows)
display=comp.copy()
for col in ["Rendimento atteso","Volatilità","Probabilità obiettivo"]: display[col]=display[col].map(lambda x:f"{x:.1%}")
for col in ["P10","Mediana","P90"]: display[col]=display[col].map(eur)
st.dataframe(display, width="stretch", hide_index=True)

st.header("5. Ottimizzatore di strategia")
avanzamento(85, "Preparazione dell'ottimizzatore")
st.caption("Genera allocazioni casuali che rispettano i guardrail della strategia scelta, ne verifica con Monte Carlo la probabilità di raggiungere l'obiettivo "
           "e propone quella con la probabilità massima e il rischio (volatilità) minimo necessario per ottenerla.")

liq_floor=max(liquidita_min, GUARDRAIL_LIQ[preset])
if capitale<=0:
    st.info("Inserisci un capitale attuale maggiore di zero per usare l'ottimizzatore.")
else:
    cash_min_opt=min(100.0, liq_floor/capitale*100.0)
    cur_w=np.array(weights)/total*100
    cur_tot=totali_gruppi(cur_w)

    with st.container(border=True):
        st.subheader(f"Guardrail della strategia '{preset}'")
        if GUARDRAIL[preset]:
            regole=[{"Vincolo":"Liquidità","Minimo":cash_min_opt/100,"Massimo":None,"Portafoglio attuale":float(cur_w[0])/100}]
            regole+=[{"Vincolo":g,"Minimo":lo/100,"Massimo":hi/100,"Portafoglio attuale":float(cur_tot[g])/100} for g,(lo,hi) in GUARDRAIL[preset].items()]
            st.dataframe(pd.DataFrame(regole), hide_index=True, width="stretch",
                         column_config={c:st.column_config.NumberColumn(format="percent") for c in ["Minimo","Massimo","Portafoglio attuale"]})
            st.caption(f"Le percentuali si riferiscono al portafoglio totale, liquidità inclusa. Liquidità minima: il maggiore tra la sidebar "
                       f"({eur(liquidita_min)}) e il minimo della strategia ({eur(GUARDRAIL_LIQ[preset])}), cioè {eur(liq_floor)}.")
        else:
            st.caption("Nessun vincolo di strategia per questo portafoglio: si applica solo la liquidità minima indicata nella sidebar.")
        viol=violazioni(cur_w, preset, tol=0.01)
        if cur_w[0] < cash_min_opt-0.01:
            viol.insert(0, f"Liquidità {cur_w[0]:.1f}% < minimo {cash_min_opt:.1f}% ({eur(liq_floor)})")
        if viol:
            st.warning("; ".join(viol)+".", title="Il portafoglio attuale non rispetta i guardrail")

    with st.form("form_ottimizzatore"):
        f1,f2=st.columns(2)
        with f1:
            n_alloc=st.select_slider("Allocazioni da generare", options=[500,1000,2000,5000], value=2000)
            tol_pp=st.slider("Tolleranza sulla probabilità massima (punti %)", min_value=0.0, max_value=5.0, value=1.0, step=0.25,
                             help="Tra le allocazioni con probabilità entro questa distanza dal massimo viene scelta quella meno volatile.")
        with f2:
            n_screen=st.select_slider("Simulazioni per allocazione (screening)", options=[500,1000,2000], value=1000,
                                      help="Prima selezione veloce. Le finaliste vengono poi verificate con il numero di simulazioni della sidebar.")
            usa_target=st.checkbox("Cerca anche il rischio minimo per una probabilità target", value=True)
            target=st.slider("Probabilità target (%)", min_value=5, max_value=99, value=70, step=1)
        avvia=st.form_submit_button("Avvia ottimizzazione", type="primary", icon=":material/tune:")

    opt_args=(preset, capitale, mensile, obiettivo, months, cash_min_opt, n_alloc, n_screen, simulazioni, tol_pp, float(target) if usa_target else None)
    if avvia:
        st.session_state["opt_args"]=opt_args

    if "opt_args" not in st.session_state:
        st.info("Imposta i parametri e premi **Avvia ottimizzazione**.")
    elif st.session_state["opt_args"]!=opt_args:
        st.info("Gli input sono cambiati dall'ultima ottimizzazione: premi **Avvia ottimizzazione** per aggiornare i risultati.")
    else:
        res=ottimizza(*opt_args)
        if res["errore"]:
            st.warning(res["errore"], title="Vincoli non soddisfacibili")
        else:
            fin=res["finaliste"]
            st.caption(f"{res['n_valide']:,} allocazioni valide simulate con {n_screen:,} scenari ciascuna; "
                       f"{len(fin)} finaliste verificate con {simulazioni:,} scenari (gli stessi della sezione 3).".replace(",", "."))
            if usa_target and len(res["proposte"])<2:
                st.warning(f"Una probabilità del {target}% non è raggiungibile entro i guardrail: il massimo verificato è {res['p_max']:.1%}.")

            # Raggruppa le etichette se due criteri portano alla stessa allocazione.
            proposte={}
            for label,i in res["proposte"].items():
                proposte.setdefault(i,[]).append(label)
            cards=st.columns(len(proposte))
            for card,(i,labels) in zip(cards,proposte.items()):
                row=fin.loc[i]
                tot=totali_gruppi(row[NAMES].to_numpy(dtype=float))
                with card, st.container(border=True):
                    st.subheader(" · ".join(labels))
                    st.metric("Probabilità obiettivo", f"{row['Probabilità obiettivo']:.1%}", delta=f"{(row['Probabilità obiettivo']-prob)*100:+.1f} pp vs attuale")
                    st.metric("Volatilità stimata", f"{row['Volatilità']:.2%}", delta=f"{(row['Volatilità']-vol)*100:+.2f} pp vs attuale", delta_color="inverse")
                    st.caption(f"Rendimento atteso {row['Rendimento atteso']:.2%} · Mediana finale {eur(row['Mediana'])} · P10 {eur(row['P10'])}  \n"
                               f"Azionario totale {tot['Azionario totale']:.1f}% · Bond {tot['Bond']:.1f}% · Oro {tot['Oro']:.1f}%")
                    pesi=pd.DataFrame({"Asset":NAMES,"Peso":[row[a]/100 for a in NAMES]})
                    st.dataframe(pesi, hide_index=True, width="stretch", column_config={"Peso":st.column_config.NumberColumn(format="percent")})
                    st.button("Applica al portafoglio", key=f"applica_{i}", icon=":material/check:", width="stretch", on_click=applica_pesi,
                              args=(weight_keys, [float(row[a]) for a in NAMES]))

            st.subheader("Probabilità vs volatilità delle allocazioni simulate")
            scelte=fin.loc[list(proposte)]
            chart_df=pd.concat([
                res["screen"].assign(Serie="Candidate (screening)"),
                pd.DataFrame({"Volatilità":fin["Volatilità"]*100,"Probabilità":fin["Probabilità obiettivo"]*100,"Serie":"Finaliste (verificate)"}),
                pd.DataFrame({"Volatilità":scelte["Volatilità"]*100,"Probabilità":scelte["Probabilità obiettivo"]*100,"Serie":"Proposte"}),
                pd.DataFrame({"Volatilità":[vol*100],"Probabilità":[prob*100],"Serie":["Attuale"]}),
            ], ignore_index=True)
            st.scatter_chart(chart_df, x="Volatilità", y="Probabilità", color="Serie", x_label="Volatilità (%)", y_label="Probabilità obiettivo (%)")

            st.subheader("Finaliste verificate")
            st.caption("Scegli un'altra allocazione tra le finaliste e applicala al portafoglio con il pulsante nella prima colonna.")
            tab=fin.sort_values(["Probabilità obiettivo","Volatilità"], ascending=[False,True]).reset_index(drop=True)
            # Pesi per riga (liquidita inclusa), nello stesso ordine della tabella (ButtonColumn restituisce la posizione della riga).
            pesi_righe=tab[NAMES].to_numpy(dtype=float).tolist()
            for g in ["Azionario totale","Bond"]:
                tab[g]=totali_gruppi(tab[NAMES].to_numpy(dtype=float))[g]
            cols_pct=NAMES+["Azionario totale","Bond"]
            tab[cols_pct]=tab[cols_pct]/100
            tab.insert(0,"Azione",":material/check: Applica")
            st.dataframe(tab[["Azione","Probabilità obiettivo","Volatilità","Rendimento atteso","Azionario totale","Bond"]+NAMES+["Mediana","P10"]],
                         hide_index=True, width="stretch",
                         column_config={**{c:st.column_config.NumberColumn(format="percent") for c in cols_pct+["Probabilità obiettivo","Volatilità","Rendimento atteso"]},
                                        "Mediana":st.column_config.NumberColumn(format="euro"),"P10":st.column_config.NumberColumn(format="euro"),
                                        "Azione":st.column_config.ButtonColumn("", pinned=True, on_click=applica_finalista, key="applica_finalista",
                                                                               args=(weight_keys, pesi_righe))})
            st.caption("Proposte basate su una simulazione con ipotesi semplificate: una probabilità più alta richiede di solito più oscillazioni. Non è una raccomandazione di investimento.")

st.header("6. Cosa modificare negli obiettivi")
st.caption("A parità di portafoglio (l'allocazione della sezione 2), quanto cambia la probabilità modificando gli input della sidebar. "
           "Gli scenari sono gli stessi della sezione 3.")
avanzamento(90, "Analisi delle leve sugli obiettivi")
target_leve=st.slider("Probabilità da raggiungere (%)", min_value=50, max_value=95, value=80, step=5, key="target_leve")
leve=analisi_leve(capitale, mensile, obiettivo, months, er, vol, simulazioni, float(target_leve))

with st.container(border=True):
    st.subheader(f"Per arrivare al {target_leve}% basta una di queste modifiche")
    if leve["base"]>=target_leve/100:
        st.success(f"Con gli input attuali la probabilità è già {leve['base']:.1%}: obiettivo raggiunto senza modifiche.")
    else:
        k1,k2,k3,k4=st.columns(4)
        k1.metric("Versamento mensile", f"{eur(leve['pmt_need'])}/mese", delta=f"+{eur(leve['pmt_need']-mensile)}", delta_color="off")
        if leve["mesi_rinvio"] is None:
            k2.metric("Rinvio dell'obiettivo", "N/D", help=f"Non basta un rinvio fino a {leve['max_extra_months']//12} anni.")
        else:
            a,m=divmod(leve["mesi_rinvio"],12)
            k2.metric("Rinvio dell'obiettivo", f"+{a} anni {m} mesi" if m else f"+{a} anni", delta=f"{(months+leve['mesi_rinvio'])/12:.1f} anni in tutto", delta_color="off")
        k3.metric("Capitale iniziale", eur(leve["pv_need"]), delta=f"+{eur(leve['pv_need']-capitale)}", delta_color="off")
        k4.metric("Obiettivo massimo", eur(leve["fv_max"]), delta=f"-{eur(obiettivo-leve['fv_max'])}", delta_color="off")

st.subheader("Effetto delle singole modifiche")
st.dataframe(leve["tabella"], hide_index=True, width="stretch",
             column_config={"Probabilità":st.column_config.NumberColumn(format="percent"),
                            "Variazione":st.column_config.NumberColumn("Variazione vs attuale", format="percent"),
                            "Versamenti aggiuntivi":st.column_config.NumberColumn(format="euro", help="Denaro in più versato rispetto al piano attuale."),
                            "pp ogni 1.000 € versati":st.column_config.NumberColumn(format="%.2f", help="Punti di probabilità guadagnati per ogni 1.000 € di versamenti aggiuntivi: indica la leva più efficiente.")})
st.caption(f"Probabilità attuale: {leve['base']:.1%}. Il rinvio prevede di continuare i versamenti mensili fino alla nuova data; "
           "impostando la nuova data nella sidebar la sezione 3 ricalcola scenari diversi, quindi può differire di circa un punto.")

st.header("7. Piano multi-obiettivo")
avanzamento(93, "Piano multi-obiettivo")
st.caption("Pianifica più obiettivi nel tempo: una rendita annua (anche solo dal rendimento, senza intaccare il capitale), spese in date precise (es. la casa) e traguardi di capitale. "
           "Il piano divide il portafoglio in **secchi**: ogni spesa ha un secchio con un'allocazione adatta alla sua scadenza, "
           "il fondo di emergenza resta in liquidità e il resto (più i versamenti mensili) va al portafoglio di crescita, che punta ai traguardi.")

# Obiettivi di esempio, creati una sola volta dai valori della sidebar; poi li modifica l'utente nella tabella.
if "obiettivi_iniziali" not in st.session_state:
    st.session_state["obiettivi_iniziali"]=pd.DataFrame({
        "Obiettivo": ["Acquisto casa", "Rendita dal rendimento", "Traguardo intermedio", "Obiettivo finale"],
        "Tipo": ["Spesa una tantum", "Rendita da rendimento", "Traguardo di capitale", "Traguardo di capitale"],
        "Importo (€)": [10000.0, 2000.0, round(obiettivo*0.4, -3), float(obiettivo)],
        "Data": [aggiungi_anni(data_inizio, 3), data_inizio, aggiungi_anni(data_inizio, 7), data_obiettivo],
        "Fine rendita": [None, data_obiettivo, None, None],
        "Probabilità minima (%)": [90, 70, 70, 60],
        "Allocazione": ["Automatica", "Automatica", None, None],
    })
editor=st.data_editor(st.session_state["obiettivi_iniziali"], key="editor_obiettivi", num_rows="dynamic", hide_index=True, width="stretch",
    column_config={
        "Obiettivo": st.column_config.TextColumn(required=True),
        "Tipo": st.column_config.SelectboxColumn(options=TIPI_OBIETTIVO, required=True,
            help="Rendita annua: importo all'anno prelevato ogni mese tra Data e Fine rendita, consumando anche il capitale. "
                 "Rendita da rendimento: come la rendita annua, ma il secchio deve valere ancora almeno il capitale iniziale alla Fine rendita. "
                 "Spesa una tantum: prelievo alla Data. "
                 "Traguardo di capitale: patrimonio totale da avere alla Data, senza prelievi."),
        "Importo (€)": st.column_config.NumberColumn(min_value=0.0, step=500.0, format="euro", required=True,
            help="Per la rendita è l'importo annuo."),
        "Data": st.column_config.DateColumn(format="DD/MM/YYYY", required=True, help="Inizio della rendita, data della spesa o del traguardo."),
        "Fine rendita": st.column_config.DateColumn(format="DD/MM/YYYY", help="Solo per le rendite: ultima data di pagamento. Per la rendita da rendimento è anche la data in cui si verifica il capitale preservato."),
        "Probabilità minima (%)": st.column_config.NumberColumn(min_value=1, max_value=99, step=1, format="%d%%", required=True,
            help="Spese e rendite: il secchio è dimensionato per pagarle con questa probabilità (per la rendita da rendimento: pagarla e preservare il capitale). "
                 "Traguardi: il portafoglio di crescita automatico è il meno volatile che li raggiunge tutti con almeno questa probabilità."),
        "Allocazione": st.column_config.SelectboxColumn(options=["Automatica"]+NOMI_SECCHI,
            help="Solo per spese e rendite: allocazione del secchio. 'Automatica' sceglie quella che richiede meno capitale alla probabilità indicata."),
    })

st.caption("Le righe di esempio vengono create una sola volta dai valori della sidebar: poi sono indipendenti, quindi aggiornale qui se cambi obiettivo o date. "
           "L'ordine delle righe è la priorità con cui il capitale viene assegnato alle spese.")

# Validazione e conversione in mesi dalla data iniziale.
spese_righe=[]; traguardi_righe=[]; scartate=[]
for i,row in editor.reset_index(drop=True).iterrows():
    nome=row["Obiettivo"] if isinstance(row["Obiettivo"], str) and row["Obiettivo"].strip() else f"Riga {i+1}"
    tipo=row["Tipo"]; importo=row["Importo (€)"]; data=row["Data"]; prob_min=row["Probabilità minima (%)"]
    if tipo not in TIPI_OBIETTIVO or pd.isna(importo) or importo<=0 or pd.isna(data) or pd.isna(prob_min):
        scartate.append(f"{nome}: dati mancanti o importo nullo"); continue
    data=pd.Timestamp(data).date()
    if data<data_inizio:
        scartate.append(f"{nome}: la data non può precedere la data iniziale"); continue
    m_a=months_between(data_inizio, data)
    if tipo in TIPI_RENDITA:
        fine=row["Fine rendita"]
        if pd.isna(fine) or pd.Timestamp(fine).date()<data:
            scartate.append(f"{nome}: manca la fine della rendita o è precedente all'inizio"); continue
        m_b=months_between(data_inizio, pd.Timestamp(fine).date())
        spese_righe.append({"nome":nome, "tipo":tipo, "importo":float(importo), "mensile":float(importo)/12, "m_a":m_a, "m_b":m_b,
                            "prob":float(prob_min)/100, "alloc":row["Allocazione"] if row["Allocazione"] in NOMI_SECCHI else "Automatica",
                            "scadenza":f"{data:%m/%Y} – {pd.Timestamp(fine).date():%m/%Y}", "preserva":tipo=="Rendita da rendimento"})
    elif tipo=="Spesa una tantum":
        spese_righe.append({"nome":nome, "tipo":tipo, "importo":float(importo), "mensile":float(importo), "m_a":m_a, "m_b":m_a,
                            "prob":float(prob_min)/100, "alloc":row["Allocazione"] if row["Allocazione"] in NOMI_SECCHI else "Automatica",
                            "scadenza":f"{data:%m/%Y}", "preserva":False})
    else:
        traguardi_righe.append({"nome":nome, "importo":float(importo), "mese":m_a, "prob":float(prob_min)/100, "data":data})
if scartate:
    st.warning("Righe ignorate: "+"; ".join(scartate)+".", title="Alcuni obiettivi non sono validi")

if not spese_righe and not traguardi_righe:
    st.info("Aggiungi almeno un obiettivo nella tabella per costruire il piano.")
else:
    # I secchi delle spese si finanziano nell'ordine della tabella: l'ordine delle righe e la priorita.
    traguardi_righe.sort(key=lambda r:r["mese"])
    orizzonte=max([r["m_b"] for r in spese_righe]+[r["mese"] for r in traguardi_righe])
    spese=tuple((r["mensile"], r["m_a"], r["m_b"], r["preserva"]) for r in spese_righe)
    traguardi=tuple((r["mese"], r["importo"]) for r in traguardi_righe)
    er_secchi,vol_secchi=stats_matrix(np.array(list(ALLOCAZIONI_SECCHI.values()), dtype=float))

    # Capitale richiesto da ogni spesa con ogni allocazione; 'Automatica' sceglie la meno costosa (a parita, la meno volatile).
    req=capitale_richiesto(spese, tuple(r["prob"] for r in spese_righe), simulazioni) if spese else np.zeros((0, len(NOMI_SECCHI)))
    emergenza=min(liquidita_min, capitale)
    disponibile=capitale-emergenza
    irraggiungibili=[]
    for j,r in enumerate(spese_righe):
        if r["alloc"]=="Automatica" and np.isfinite(req[j]).any():
            vicine=np.flatnonzero(req[j]<=req[j].min()*1.005)
            r["k"]=int(vicine[np.argmin(vol_secchi[vicine])]); r["auto"]=True
        elif r["alloc"]=="Automatica":
            r["k"]=0; r["auto"]=True
        else:
            r["k"]=NOMI_SECCHI.index(r["alloc"]); r["auto"]=False
        r["richiesto"]=float(req[j, r["k"]])
        if not np.isfinite(r["richiesto"]):
            # Capitale non preservabile con questa probabilita: nessun capitale basta, il secchio resta vuoto.
            irraggiungibili.append(r["nome"]); r["richiesto"]=float("nan"); r["assegnato"]=0.0; continue
        r["assegnato"]=min(r["richiesto"], disponibile); disponibile-=r["assegnato"]
    pv_crescita=disponibile
    mancante=sum(r["richiesto"]-r["assegnato"] for r in spese_righe if np.isfinite(r["richiesto"]))

    alloc_crescita=st.selectbox("Allocazione del portafoglio di crescita", ["Automatica"]+NOMI_SECCHI, key="alloc_crescita",
        help="'Automatica': la meno volatile che raggiunge ogni traguardo con la sua probabilità minima; se nessuna ci riesce, quella con la probabilità più alta di raggiungere tutti gli obiettivi.")
    W_tutte=tuple(tuple(float(x) for x in w) for w in ALLOCAZIONI_SECCHI.values())
    piano=simula_piano(spese, tuple(r["assegnato"] for r in spese_righe), tuple(W_tutte[r["k"]] for r in spese_righe),
                       emergenza, pv_crescita, mensile, W_tutte, traguardi, orizzonte, simulazioni)
    if alloc_crescita=="Automatica":
        ok=np.flatnonzero(np.all(piano["traguardi"]>=np.array([r["prob"] for r in traguardi_righe])[None,:]-1e-12, axis=1)) if traguardi else np.array([], dtype=int)
        if len(ok):
            kg=int(ok[np.argmin(vol_secchi[ok])])
        else:
            vicine=np.flatnonzero(piano["tutti"]>=piano["tutti"].max()-0.005)
            kg=int(vicine[np.argmin(vol_secchi[vicine])])
    else:
        kg=NOMI_SECCHI.index(alloc_crescita)

    # Confronto: tutto in un unico portafoglio con l'allocazione della sezione 2, prelievi compresi.
    unico=simula_piano(spese, (0.0,)*len(spese), (W_tutte[0],)*len(spese), 0.0, float(capitale), mensile,
                       (tuple(float(x) for x in w*100),), traguardi, orizzonte, simulazioni)

    m1,m2,m3,m4=st.columns(4)
    m1.metric("Probabilità di raggiungere tutti gli obiettivi", f"{piano['tutti'][kg]:.1%}",
              delta=f"{(piano['tutti'][kg]-unico['tutti'][0])*100:+.1f} pp vs portafoglio unico", delta_color="normal")
    m2.metric("Capitale accantonato per spese e rendite", eur(sum(r["assegnato"] for r in spese_righe)))
    m3.metric("Portafoglio di crescita iniziale", eur(pv_crescita), delta=f"{NOMI_SECCHI[kg]} + {eur(mensile)}/mese", delta_color="off")
    m4.metric("Fondo di emergenza (liquidità)", eur(emergenza))
    if mancante>0.5:
        scoperti=[r["nome"] for r in spese_righe if r["richiesto"]-r["assegnato"]>0.5]
        st.warning(f"Per coprire spese e rendite con le probabilità indicate servono altri {eur(mancante)} di capitale iniziale. "
                   f"Restano in parte scoperti: {', '.join(scoperti)}; la parte mancante verrà prelevata dal portafoglio di crescita quando serve. "
                   "Puoi abbassare la probabilità minima, ridurre gli importi, spostare le date o ridurre la liquidità minima.",
                   title="Capitale iniziale insufficiente")
        st.caption("Il capitale va ai secchi nell'ordine delle righe della tabella: sposta in alto gli obiettivi con priorità più alta.")
    if irraggiungibili:
        st.warning(f"Con l'allocazione e la probabilità indicate nessun capitale basta a preservare il capitale di: {', '.join(irraggiungibili)} "
                   "(il secchio perde valore troppo spesso). Abbassa la probabilità minima, allunga la rendita o scegli un'altra allocazione.",
                   title="Capitale non preservabile")
    if any(r["preserva"] for r in spese_righe):
        st.caption("Rendita da rendimento: il secchio è dimensionato perché paghi la rendita e alla fine valga ancora almeno il capitale accantonato, "
                   "in termini nominali (l'inflazione non è considerata). Indicativamente serve un capitale pari alla rendita annua divisa per il rendimento "
                   "prudente dell'allocazione, quindi molto più che per una rendita che consuma il capitale.")

    st.subheader("I secchi del piano")
    righe=[{"Secchio":"Fondo di emergenza", "Tipo":"Riserva", "Scadenza":"—", "Allocazione":"Liquidità",
            "Capitale richiesto":emergenza, "Capitale assegnato":emergenza, "Probabilità minima":None,
            "Coperto dal secchio":None, "Capitale preservato":None, "Pagato (piano)":None, "Pagato (portafoglio unico)":None}]
    for j,r in enumerate(spese_righe):
        righe.append({"Secchio":r["nome"], "Tipo":r["tipo"], "Scadenza":r["scadenza"],
                      "Allocazione":NOMI_SECCHI[r["k"]]+(" (automatica)" if r["auto"] else ""),
                      "Capitale richiesto":r["richiesto"], "Capitale assegnato":r["assegnato"], "Probabilità minima":r["prob"],
                      "Coperto dal secchio":float(piano["coperto_preservato" if r["preserva"] else "coperto"][j]),
                      "Capitale preservato":float(piano["preservato"][j]) if r["preserva"] else None, "Pagato (piano)":float(piano["pagato"][kg,j]),
                      "Pagato (portafoglio unico)":float(unico["pagato"][0,j])})
    righe.append({"Secchio":"Portafoglio di crescita", "Tipo":"Traguardi", "Scadenza":f"fino a {orizzonte/12:.1f} anni",
                  "Allocazione":NOMI_SECCHI[kg]+(" (automatica)" if alloc_crescita=="Automatica" else ""),
                  "Capitale richiesto":None, "Capitale assegnato":pv_crescita, "Probabilità minima":None,
                  "Coperto dal secchio":None, "Capitale preservato":None, "Pagato (piano)":None, "Pagato (portafoglio unico)":None})
    st.dataframe(pd.DataFrame(righe), hide_index=True, width="stretch",
                 column_config={**{c:st.column_config.NumberColumn(format="euro") for c in ["Capitale richiesto","Capitale assegnato"]},
                                **{c:st.column_config.NumberColumn(format="percent") for c in ["Probabilità minima","Coperto dal secchio","Pagato (piano)","Pagato (portafoglio unico)"]},
                                "Coperto dal secchio":st.column_config.NumberColumn(format="percent", help="Probabilità che il secchio da solo paghi tutto (rendita da rendimento: e preservi il capitale)."),
                                "Capitale preservato":st.column_config.NumberColumn(format="percent", help="Solo rendita da rendimento: probabilità che alla fine della rendita il secchio valga almeno il capitale accantonato."),
                                "Pagato (piano)":st.column_config.NumberColumn(format="percent", help="Probabilità che venga pagato, anche attingendo al portafoglio di crescita."),
                                "Pagato (portafoglio unico)":st.column_config.NumberColumn(format="percent", help="Tutto il capitale in un unico portafoglio con l'allocazione della sezione 2.")})

    if traguardi_righe:
        st.subheader("Traguardi di capitale")
        st.dataframe(pd.DataFrame([{"Traguardo":r["nome"], "Data":r["data"], "Patrimonio obiettivo":r["importo"], "Probabilità minima":r["prob"],
                                    "Probabilità (piano)":float(piano["traguardi"][kg,i]), "P10 (piano)":float(piano["trag_p10"][kg,i]),
                                    "Mediana (piano)":float(piano["trag_mediana"][kg,i]), "Probabilità (portafoglio unico)":float(unico["traguardi"][0,i])}
                                   for i,r in enumerate(traguardi_righe)]),
                     hide_index=True, width="stretch",
                     column_config={"Data":st.column_config.DateColumn(format="DD/MM/YYYY"),
                                    **{c:st.column_config.NumberColumn(format="euro") for c in ["Patrimonio obiettivo","P10 (piano)","Mediana (piano)"]},
                                    **{c:st.column_config.NumberColumn(format="percent") for c in ["Probabilità minima","Probabilità (piano)","Probabilità (portafoglio unico)"]}})
        st.caption("I traguardi si verificano sul patrimonio totale (tutti i secchi più il fondo di emergenza), dopo i prelievi del mese.")

    g1,g2=st.columns(2)
    with g1:
        st.subheader("Evoluzione del patrimonio totale")
        fan=pd.DataFrame({"Anno":piano["anni"], "P10":piano["p10"][:,kg], "Mediana":piano["mediana"][:,kg], "P90":piano["p90"][:,kg],
                          "Mediana portafoglio unico":unico["mediana"][:,0]})
        banda=alt.Chart(fan).mark_area(opacity=0.25).encode(x=alt.X("Anno:Q", title="Anni"), y=alt.Y("P10:Q", title="Patrimonio (€)"), y2="P90:Q",
                                                             tooltip=[alt.Tooltip("Anno:Q", format=".1f"), alt.Tooltip("P10:Q", format=",.0f"), alt.Tooltip("P90:Q", format=",.0f")])
        linee=alt.Chart(fan.melt(id_vars="Anno", value_vars=["Mediana","Mediana portafoglio unico"], var_name="Serie", value_name="Valore")).mark_line().encode(
            x="Anno:Q", y="Valore:Q", color=alt.Color("Serie:N", title=None, legend=alt.Legend(orient="bottom")),
            strokeDash=alt.StrokeDash("Serie:N", legend=None), tooltip=["Serie:N", alt.Tooltip("Anno:Q", format=".1f"), alt.Tooltip("Valore:Q", format=",.0f")])
        livelli=[banda, linee]
        if traguardi_righe:
            punti=pd.DataFrame({"Anno":[r["mese"]/12 for r in traguardi_righe], "Valore":[r["importo"] for r in traguardi_righe], "Traguardo":[r["nome"] for r in traguardi_righe]})
            livelli.append(alt.Chart(punti).mark_point(shape="diamond", size=120, filled=True, color="#d62728").encode(
                x="Anno:Q", y="Valore:Q", tooltip=["Traguardo:N", alt.Tooltip("Valore:Q", format=",.0f")]))
        st.altair_chart(alt.layer(*livelli), width="stretch", alt="Patrimonio totale del piano: banda P10-P90, mediana e traguardi")
        st.caption("Banda: scenari tra P10 e P90 del piano. Rombi: traguardi di capitale.")
    with g2:
        st.subheader("Composizione media dei secchi")
        comp_secchi=pd.DataFrame(piano["medie_secchi"], columns=["Fondo di emergenza"]+[r["nome"] for r in spese_righe])
        comp_secchi["Portafoglio di crescita"]=piano["medie_crescita"][:,kg]
        comp_secchi["Anno"]=piano["anni"]
        st.area_chart(comp_secchi.set_index("Anno"), stack=True, x_label="Anni", y_label="Valore medio (€)",
                      alt="Valore medio di ogni secchio nel tempo")
        st.caption("Man mano che le spese vengono pagate i loro secchi si svuotano e il residuo passa al portafoglio di crescita.")

    # Allocazione complessiva di oggi: media dei secchi pesata per il capitale assegnato.
    st.subheader("Allocazione complessiva iniziale")
    if capitale>0:
        pesi_tot=np.array(ALLOCAZIONI_SECCHI["Liquidità"], dtype=float)*emergenza
        for r in spese_righe: pesi_tot=pesi_tot+np.array(W_tutte[r["k"]])*r["assegnato"]
        pesi_tot=(pesi_tot+np.array(W_tutte[kg])*pv_crescita)/capitale
        # Il campo Liquidita della sezione 2 non accetta valori sotto il minimo: si arrotonda e si ribilanciano le altre asset class.
        pesi_tot=np.round(pesi_tot, 2)
        if pesi_tot[0]<liquidita_min_pct:
            altri=pesi_tot[1:]; pesi_tot[0]=liquidita_min_pct
            if altri.sum()>0: pesi_tot[1:]=altri/altri.sum()*(100-liquidita_min_pct)
        er_tot,vol_tot=portfolio_stats(pesi_tot/100)
        a1,a2=st.columns([2,1])
        with a1:
            st.dataframe(pd.DataFrame({"Asset":NAMES, "Peso oggi":pesi_tot/100, "Sezione 2":w}), hide_index=True, width="stretch",
                         column_config={c:st.column_config.NumberColumn(format="percent") for c in ["Peso oggi","Sezione 2"]})
        with a2:
            st.metric("Rendimento atteso oggi", f"{er_tot:.2%}")
            st.metric("Volatilità oggi", f"{vol_tot:.2%}")
            st.button("Applica alla sezione 2", icon=":material/check:", width="stretch", key="applica_piano", on_click=applica_pesi,
                      args=(weight_keys, pesi_tot.tolist()))
        st.caption("È solo la fotografia di oggi: con il passare del tempo i secchi delle spese si svuotano e il portafoglio diventa più orientato alla crescita. "
                   "Per questo la simulazione della sezione 3, che tiene fissa l'allocazione e non considera i prelievi, dà risultati diversi da questo piano.")

    with st.expander("Capitale richiesto da ogni spesa e rendita per allocazione"):
        if spese_righe:
            tab_req=pd.DataFrame(np.where(np.isfinite(req), req, np.nan), columns=NOMI_SECCHI)
            tab_req.insert(0, "Obiettivo", [f"{r['nome']} ({r['prob']:.0%})" for r in spese_righe])
            st.dataframe(tab_req, hide_index=True, width="stretch", column_config={c:st.column_config.NumberColumn(format="euro") for c in NOMI_SECCHI})
            st.caption("Capitale da accantonare oggi perché il secchio paghi l'obiettivo con la probabilità minima (vuoto: capitale non preservabile). Con probabilità alte e scadenze brevi "
                       "conviene la prudenza (le perdite costano più dei guadagni attesi); con scadenze lunghe e probabilità più basse diventa conveniente più azionario.")
        st.dataframe(pd.DataFrame({"Allocazione":NOMI_SECCHI, "Rendimento atteso":er_secchi, "Volatilità":vol_secchi,
                                   **{n:np.array([ALLOCAZIONI_SECCHI[k][j] for k in NOMI_SECCHI])/100 for j,n in enumerate(NAMES)}}),
                     hide_index=True, width="stretch",
                     column_config={c:st.column_config.NumberColumn(format="percent") for c in ["Rendimento atteso","Volatilità"]+NAMES})
    st.caption(f"Simulazione con rendimenti mensili correlati per asset class ({simulazioni:,} scenari, seed {SEED_PIANO}), diversi da quelli delle sezioni 3-6. ".replace(",", ".")+
               "Le rendite sono prelievi mensili (importo annuo / 12), non dividendi: il modello usa solo il rendimento totale. "
               "La rendita da rendimento preleva lo stesso importo ma richiede che il capitale del secchio resti intatto alla fine. "
               "Non è una raccomandazione di investimento.")

st.header("8. Ipotesi del modello")
with st.expander("Modifica rendimento e volatilità delle asset class"):
    st.info("In questa versione le ipotesi sottostanti sono mostrate per trasparenza. Modificale nel dizionario ASSET nel file Python se vuoi effettuare stress test strutturali.")
    assumptions=pd.DataFrame([{"Asset":n,"Rendimento annuo":v["return"],"Volatilità annua":v["vol"]} for n,v in ASSET.items()])
    st.dataframe(assumptions.style.format({"Rendimento annuo":"{:.1%}","Volatilità annua":"{:.1%}"}),width="stretch",hide_index=True)

csv=comp.to_csv(index=False).encode("utf-8")
st.download_button("Scarica confronto strategie CSV", csv, "confronto_strategie.csv", "text/csv")
st.caption("Nota metodologica: simulazione lognormale mensile del portafoglio aggregato, con versamenti a fine mese. Non considera fiscalità, costi, inflazione, cambi, ribilanciamenti o rendimenti variabili nel tempo.")

# Caricamento completato: la barra sparisce e non ricompare nei rerun successivi.
slot_barra.empty()
st.session_state["app_caricata"]=True
