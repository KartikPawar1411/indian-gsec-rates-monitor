# INR Rates Monitor — Interview guide

## 60-second explanation

"It's a monitor of the INR rates complex built only on official public data. At the front
end I track RBI's policy corridor (repo, SDF floor, MSF ceiling) against the overnight
money market from CCIL and RBI's Money Market Operations release, so you can see where TREPS
and call money sit in the corridor and how much liquidity RBI is absorbing. For the curve I
take CCIL's daily Nelson-Siegel-Svensson parameters, rebuild zero, par and forward curves,
and compute slopes, flies, forwards and DV01s. I compare CCIL's own benchmark yields to the
curve to find which securities are rich or cheap. One example of the validation: CCIL
doesn't state the curve's compounding convention, so I tested all three against its
benchmark bonds, and continuous compounding fits best."

## Concepts it tests

* RBI's LAF corridor; SDF as the effective floor in surplus liquidity; WACR as operating target
* Money-market instruments: call, TREPS (tri-party repo), market repo, T-Bills, CD/CP
* Zero vs par vs forward curves; discount factors; compounding conventions
* Nelson-Siegel-Svensson: factor interpretation (level, slope, curvature)
* DV01, modified duration, convexity; curve trades (steepeners, butterflies) and DV01-neutrality
* Relative value vs the fitted curve; on-the-run liquidity premium; SDL credit spreads
* Why PCA on yield *changes* gives level, slope and curvature

## Derivations to know

* Par yield: price at par ⇒ 1 = (c/2)Σ DF(t_i) + DF(T) ⇒ c = 2(1 − DF(T))/Σ DF(t_i).
* Forward: DF(t1)/DF(t2) = e^{f(t2−t1)} ⇒ f = ln(DF1/DF2)/(t2 − t1). 5y5y = (10·z10 − 5·z5)/5
  under continuous compounding.
* DV01 = −∂P/∂y × 0.0001 ≈ ModDur × P × 0.0001. A 2s10s steepener sized DV01-neutral:
  N₂/N₁₀ = DV01₁₀/DV01₂.
* Money-market yield → continuous zero: P = 1/(1 + y d/365) ⇒ z = ln(1 + y d/365)·365/d.

## Likely questions

1. *Why are overnight rates below repo?* Surplus liquidity: banks park excess funds at the SDF
   (floor), so TREPS and market repo clear between SDF and repo. The size of SDF balances
   confirms it.
2. *What does the NSS β0, β1 mean?* β0 = long-run level, β0 + β1 = instantaneous short rate,
   β2/β3 = humps at τ1/τ2.
3. *How did you decide the compounding?* Priced CCIL's benchmark bonds on the curve under each
   convention and compared implied YTM with CCIL's quotes (RMSE 5.8 bp continuous vs 12.5
   semi-annual vs 24.6 annual), robust to the unknown maturity date within the year.
4. *Is a +20 bp residual a trade?* Not by itself. Check liquidity (on- vs off-the-run),
   whether the bond is in the fitting sample, repo specialness, bid-ask and carry/roll-down.
   Then size DV01-neutral against neighbouring bonds.

## Harder follow-ups

* *Why is the curve 30–50 bp below T-Bills?* Likely because the fit is weighted to bonds.
  T-Bills have their own supply (weekly auctions, cash management bills) and demand (MMFs,
  banks for SLR). Basis differences add a few bp. I flag it and leave the data as published.
* *How would you build your own curve?* Bootstrap or NSS-fit to NDS-OM traded prices with
  liquidity weights, constrained to T-Bills at the short end, and cross-check against MIBOR-OIS.
* *What would PCA tell you here?* About 85–90 % of daily variance in level, 5–10 % slope,
  1–3 % curvature (typical for G-Sec curves). It needs ≥ 60 days, which is why it is withheld
  until history accumulates.

## Limitations and improvements

* Snapshot feeds give short history. Next: CCIL Excel exports and FBIL imports for 1–2 years.
* Add MIBOR-OIS (FBIL) for the swap curve and OIS-bond spreads; carry and roll-down by tenor;
  auction calendar and cut-off yields from RBI press releases.

## New modules — likely questions

* *How do you compute roll-down?* Reprice the bond on the unchanged zero curve 3 months later
  and subtract the return at an unchanged own yield. Using par yields off coupon dates leaks a
  convention artefact (~0.4 bp × duration) — my flat-curve test caught it.
* *What did the MPC event study show?* On the four 2026 decisions in RBI's listing, G-Sec
  indices rallied ~0.5–1.0 % over [−1,+1] around the three holds and fell ~0.1–0.4 % around the
  October 25 bp hike. Four events, one hike: descriptive; the window mixes decision, stance
  and guidance.
* *Why not use the CCIL curve for the event study?* CCIL's public page shows two days; the NSE
  G-Sec indices give daily history back to January 2025.
