# Run By Nobody — Julia Commercial Verification Daemon (v1.0)
# Persistent TCP loopback server on 127.0.0.1:9824 for sub-5ms, exact-math verification.
using Sockets
using JSON3
using Printf
using Random
using Statistics

const PORT = parse(Int, get(ENV, "RBN_JULIA_PORT", "9824"))

# Convert dollar float/string/int cleanly into exact integer cents to eliminate float drift.
function to_cents(val)::Union{Int64, Nothing}
    if val === nothing
        return nothing
    elseif val isa Integer
        return Int64(val) * 100
    elseif val isa AbstractFloat
        return round(Int64, val * 100.0)
    elseif val isa AbstractString
        s = strip(replace(val, "\$" => "", "," => ""))
        if isempty(s) || lowercase(s) in ("?", "blur", "na", "n/a", "missing", "null")
            return nothing
        end
        parsed = tryparse(Float64, s)
        return parsed === nothing ? nothing : round(Int64, parsed * 100.0)
    end
    return nothing
end

fmt_dollars(cents::Int64) = @sprintf("%.2f", cents / 100.0)

function jget(d, key::Symbol, default=nothing)
    haskey(d, key) && return d[key]
    s = String(key)
    haskey(d, s) && return d[s]
    return default
end

function handle_tie_out_payouts(req)
    rows = jget(req, :rows, [])
    stated_total_c = to_cents(jget(req, :stated_total, nothing))

    prize_sum_c::Int64 = 0
    paid_sum_c::Int64 = 0
    mismatches = Any[]

    for (idx, row) in enumerate(rows)
        label = string(jget(row, :label, "row_$(idx)"))
        p_c = to_cents(jget(row, :prize, 0))
        a_c = to_cents(jget(row, :paid, 0))
        p_val = p_c === nothing ? Int64(0) : p_c
        a_val = a_c === nothing ? Int64(0) : a_c
        prize_sum_c += p_val
        paid_sum_c += a_val
        if p_val != a_val
            push!(mismatches, Dict(
                "row_index" => idx,
                "label" => label,
                "prize" => fmt_dollars(p_val),
                "paid" => fmt_dollars(a_val),
                "diff" => fmt_dollars(a_val - p_val),
            ))
        end
    end

    totals_tie = (prize_sum_c == paid_sum_c) && (stated_total_c === nothing || prize_sum_c == stated_total_c)
    hidden_row_error = totals_tie && !isempty(mismatches)

    return Dict(
        "status" => "OK",
        "exact_match" => totals_tie && isempty(mismatches),
        "totals_tie" => totals_tie,
        "hidden_row_error" => hidden_row_error,
        "stated_total" => stated_total_c === nothing ? nothing : fmt_dollars(stated_total_c),
        "prize_sum" => fmt_dollars(prize_sum_c),
        "paid_sum" => fmt_dollars(paid_sum_c),
        "mismatch_count" => length(mismatches),
        "mismatches" => mismatches,
        "warning" => hidden_row_error ? "Totals tie out, but row-level offsets hide $(length(mismatches)) mismatched rows." : "",
    )
end

function handle_verify_invoice(req)
    items = jget(req, :items, [])
    tax_c = something(to_cents(jget(req, :tax, 0)), Int64(0))
    stated_c = to_cents(jget(req, :stated_total, nothing))

    subtotal_c::Int64 = 0
    normalized = Any[]
    for (idx, item) in enumerate(items)
        name = string(jget(item, :item, "item_$(idx)"))
        amt_c = to_cents(jget(item, :amount, nothing))
        if amt_c === nothing
            qty = Float64(jget(item, :qty, 1))
            unit_c = something(to_cents(jget(item, :unit_price, 0)), Int64(0))
            amt_c = round(Int64, qty * unit_c)
        end
        subtotal_c += amt_c
        push!(normalized, Dict("item" => name, "amount" => fmt_dollars(amt_c)))
    end

    computed_total_c = subtotal_c + tax_c
    matches = stated_c === nothing ? true : (computed_total_c == stated_c)
    diff_c = stated_c === nothing ? Int64(0) : (computed_total_c - stated_c)

    return Dict(
        "status" => "OK",
        "match" => matches,
        "subtotal" => fmt_dollars(subtotal_c),
        "tax" => fmt_dollars(tax_c),
        "computed_total" => fmt_dollars(computed_total_c),
        "stated_total" => stated_c === nothing ? nothing : fmt_dollars(stated_c),
        "diff" => fmt_dollars(diff_c),
        "items" => normalized,
    )
end

function handle_audit_csv(req)
    rows = jget(req, :rows, [])
    seen_refs = Dict{String, Int}()
    duplicate_refs = Any[]
    blank_prices = Any[]
    same_day_flips = Any[]

    # Map (date, abs_cents) -> list of (ref, signed_cents)
    by_day_abs = Dict{Tuple{String, Int64}, Vector{Tuple{String, Int64}}}()

    for (idx, row) in enumerate(rows)
        ref = strip(string(jget(row, :ref, "row_$(idx)")))
        dt = strip(string(jget(row, :date, "")))
        price_raw = jget(row, :price, jget(row, :amount, nothing))
        cents = to_cents(price_raw)

        if haskey(seen_refs, ref)
            push!(duplicate_refs, Dict("ref" => ref, "first_row" => seen_refs[ref], "dup_row" => idx))
        else
            seen_refs[ref] = idx
        end

        if cents === nothing
            push!(blank_prices, Dict("ref" => ref, "row" => idx, "raw" => string(price_raw)))
        else
            key = (dt, abs(cents))
            entries = get!(by_day_abs, key, Tuple{String, Int64}[])
            for (prev_ref, prev_c) in entries
                if prev_c == -cents && cents != 0
                    push!(same_day_flips, Dict(
                        "date" => dt,
                        "ref_a" => prev_ref,
                        "amount_a" => fmt_dollars(prev_c),
                        "ref_b" => ref,
                        "amount_b" => fmt_dollars(cents),
                    ))
                end
            end
            push!(entries, (ref, cents))
        end
    end

    return Dict(
        "status" => "OK",
        "total_rows" => length(rows),
        "clean" => isempty(duplicate_refs) && isempty(blank_prices) && isempty(same_day_flips),
        "duplicate_refs" => duplicate_refs,
        "blank_prices" => blank_prices,
        "same_day_sign_flips" => same_day_flips,
    )
end

function handle_flag_pool_log(req)
    rows = jget(req, :rows, [])
    cl_min = Float64(jget(req, :chlorine_min, 1.0))
    cl_max = Float64(jget(req, :chlorine_max, 3.0))
    ph_min = Float64(jget(req, :ph_min, 7.2))
    ph_max = Float64(jget(req, :ph_max, 7.8))

    seen = Set{String}()
    out = Any[]

    for row in rows
        dt = strip(string(jget(row, :date, "")))
        tm = strip(string(jget(row, :time, "")))
        cl_raw = strip(string(jget(row, :chlorine, "")))
        ph_raw = strip(string(jget(row, :pH, jget(row, :ph, ""))))

        flags = String[]
        cl_val = tryparse(Float64, cl_raw)
        ph_val = tryparse(Float64, ph_raw)

        if cl_val !== nothing && (cl_val < cl_min || cl_val > cl_max)
            push!(flags, "CHLORINE_OUT_OF_RANGE")
        end
        if ph_val !== nothing && (ph_val < ph_min || ph_val > ph_max)
            push!(flags, "PH_OUT_OF_RANGE")
        end

        sig = "$(dt)|$(tm)|$(cl_raw)|$(ph_raw)"
        is_dup = sig in seen
        push!(seen, sig)
        if is_dup
            push!(flags, "DUPLICATE")
        end

        push!(out, Dict(
            "date" => dt,
            "time" => tm,
            "chlorine" => cl_raw,
            "pH" => ph_raw,
            "flag" => isempty(flags) ? "OK" : join(flags, ";"),
            "is_duplicate" => is_dup,
        ))
    end

    return Dict("status" => "OK", "rows" => out)
end

function handle_verify_tip_pool(req)
    pool_c = to_cents(jget(req, :pool_total, 0))
    pool_val = pool_c === nothing ? Int64(0) : pool_c
    staff = jget(req, :staff, [])

    total_hours = 0.0
    missing_hours = Any[]
    for (idx, s) in enumerate(staff)
        h_raw = jget(s, :hours, nothing)
        h = h_raw === nothing ? nothing : tryparse(Float64, string(h_raw))
        if h === nothing || h < 0
            push!(missing_hours, Dict("row" => idx, "name" => string(jget(s, :name, "staff_$(idx)"))))
        else
            total_hours += h
        end
    end

    paid_sum_c::Int64 = 0
    mismatches = Any[]
    breakdown = Any[]

    for (idx, s) in enumerate(staff)
        nm = string(jget(s, :name, "staff_$(idx)"))
        h_raw = jget(s, :hours, nothing)
        h = h_raw === nothing ? nothing : tryparse(Float64, string(h_raw))
        paid_c = something(to_cents(jget(s, :paid, 0)), Int64(0))
        paid_sum_c += paid_c

        if h === nothing || h < 0 || total_hours <= 0.0
            push!(breakdown, Dict("name" => nm, "hours" => nothing, "expected" => nothing, "paid" => fmt_dollars(paid_c), "flag" => "MISSING_HOURS"))
            continue
        end

        exp_c = round(Int64, pool_val * (h / total_hours))
        diff_c = paid_c - exp_c
        flag = diff_c == 0 ? "MATCH" : (diff_c < 0 ? "UNDERPAID" : "OVERPAID")
        entry = Dict("name" => nm, "hours" => h, "expected" => fmt_dollars(exp_c), "paid" => fmt_dollars(paid_c), "diff" => fmt_dollars(diff_c), "flag" => flag)
        push!(breakdown, entry)
        if abs(diff_c) > 1
            push!(mismatches, entry)
        end
    end

    pool_drift_c = paid_sum_c - pool_val
    return Dict(
        "status" => "OK",
        "pool_total" => fmt_dollars(pool_val),
        "paid_sum" => fmt_dollars(paid_sum_c),
        "pool_drift" => fmt_dollars(pool_drift_c),
        "total_hours" => round(total_hours, digits=2),
        "clean" => isempty(missing_hours) && isempty(mismatches) && pool_drift_c == 0,
        "missing_hours" => missing_hours,
        "mismatches" => mismatches,
        "breakdown" => breakdown,
    )
end

function handle_audit_price_drift(req)
    sheet_raw = jget(req, :price_sheet, Dict())
    agreed = Dict{String, Int64}()
    for (k, v) in pairs(sheet_raw)
        c = to_cents(v)
        if c !== nothing
            agreed[uppercase(strip(string(k)))] = c
        end
    end

    lines = jget(req, :invoice_lines, [])
    seen = Dict{String, Int}()
    flags = Any[]
    total_overcharge_c::Int64 = 0

    for (idx, ln) in enumerate(lines)
        sku = uppercase(strip(string(jget(ln, :sku, "SKU_$(idx)"))))
        qty = Float64(jget(ln, :qty, 1))
        unit_c = to_cents(jget(ln, :unit_price, nothing))
        stated_c = to_cents(jget(ln, :line_total, nothing))

        if haskey(seen, sku)
            push!(flags, Dict("row" => idx, "sku" => sku, "flag" => "DUPLICATE_SKU_LINE", "detail" => "Also appears on row $(seen[sku])"))
        else
            seen[sku] = idx
        end

        if unit_c !== nothing && haskey(agreed, sku)
            delta_unit_c = unit_c - agreed[sku]
            if delta_unit_c > 0
                over_c = round(Int64, delta_unit_c * qty)
                total_overcharge_c += over_c
                push!(flags, Dict(
                    "row" => idx,
                    "sku" => sku,
                    "flag" => "PRICE_HIKE",
                    "agreed_unit" => fmt_dollars(agreed[sku]),
                    "billed_unit" => fmt_dollars(unit_c),
                    "qty" => qty,
                    "overcharge" => fmt_dollars(over_c),
                ))
            end
        end

        if unit_c !== nothing && stated_c !== nothing
            calc_c = round(Int64, unit_c * qty)
            if calc_c != stated_c
                push!(flags, Dict(
                    "row" => idx,
                    "sku" => sku,
                    "flag" => "LINE_MATH_ERROR",
                    "expected_line_total" => fmt_dollars(calc_c),
                    "billed_line_total" => fmt_dollars(stated_c),
                    "diff" => fmt_dollars(stated_c - calc_c),
                ))
            end
        end
    end

    return Dict(
        "status" => "OK",
        "lines_audited" => length(lines),
        "clean" => isempty(flags),
        "total_overcharge" => fmt_dollars(total_overcharge_c),
        "flag_count" => length(flags),
        "flags" => flags,
    )
end

function handle_ev_proof_sheet(req)
    outcomes = jget(req, :outcomes, [])
    cost = Float64(jget(req, :cost, 0.0))
    seed = Int(jget(req, :seed, 42))
    sims = clamp(Int(jget(req, :sims, 5000)), 100, 10000)

    probs = Float64[]
    vals = Float64[]
    for o in outcomes
        push!(probs, Float64(jget(o, :prob, 0.0)))
        push!(vals, Float64(jget(o, :value, 0.0)))
    end

    prob_sum = sum(probs)
    prob_ok = abs(prob_sum - 1.0) <= 1e-6
    norm_probs = prob_sum > 0 ? probs ./ prob_sum : probs

    gross_ev = sum(norm_probs .* vals)
    net_ev = gross_ev - cost
    edge_pct = cost > 0 ? (net_ev / cost) * 100.0 : 0.0
    var_val = sum(norm_probs .* ((vals .- gross_ev) .^ 2))
    std_val = sqrt(max(var_val, 0.0))

    # Reproducible seeded Monte Carlo
    rng = MersenneTwister(seed)
    cdf = cumsum(norm_probs)
    draws = Vector{Float64}(undef, sims)
    losses = 0
    for i in 1:sims
        u = rand(rng)
        idx = searchsortedfirst(cdf, u)
        idx = clamp(idx, 1, length(vals))
        net = vals[idx] - cost
        draws[i] = net
        if net < 0
            losses += 1
        end
    end
    sort!(draws)
    p05 = draws[max(1, Int(floor(0.05 * sims)))]
    p50 = draws[max(1, Int(floor(0.50 * sims)))]
    p95 = draws[max(1, Int(floor(0.95 * sims)))]

    return Dict(
        "status" => "OK",
        "seed" => seed,
        "sims" => sims,
        "prob_sum" => round(prob_sum, digits=6),
        "prob_sum_valid" => prob_ok,
        "cost" => round(cost, digits=4),
        "analytical_gross_ev" => round(gross_ev, digits=4),
        "analytical_net_ev" => round(net_ev, digits=4),
        "edge_pct" => round(edge_pct, digits=3),
        "std_dev" => round(std_val, digits=4),
        "mc_mean_net" => round(mean(draws), digits=4),
        "mc_p05_net" => round(p05, digits=4),
        "mc_p50_net" => round(p50, digits=4),
        "mc_p95_net" => round(p95, digits=4),
        "mc_loss_rate_pct" => round((losses / sims) * 100.0, digits=2),
        "disclaimer" => "Analytical simulation only. No wagering facilitation, no real-money game operation, no financial/legal advice.",
    )
end

function dispatch(req)
    action = string(get(req, :action, ""))
    if action == "ping"
        return Dict("status" => "OK", "message" => "PONG", "engine" => "Julia $(VERSION) RBN Verification Core")
    elseif action == "tie_out_payouts"
        return handle_tie_out_payouts(req)
    elseif action == "verify_invoice"
        return handle_verify_invoice(req)
    elseif action == "audit_csv"
        return handle_audit_csv(req)
    elseif action == "flag_pool_log"
        return handle_flag_pool_log(req)
    elseif action == "verify_tip_pool"
        return handle_verify_tip_pool(req)
    elseif action == "audit_price_drift"
        return handle_audit_price_drift(req)
    elseif action == "ev_proof_sheet"
        return handle_ev_proof_sheet(req)
    else
        return Dict("status" => "ERROR", "message" => "Unknown action: $(action)")
    end
end

function start_server()
    server = listen(IPv4(127, 0, 0, 1), PORT)
    println("[RBN-JULIA] Verification daemon listening on 127.0.0.1:$(PORT)...")
    flush(stdout)

    while true
        sock = accept(server)
        @async begin
            try
                line = readline(sock)
                if !isempty(line)
                    req = JSON3.read(line, Dict{Symbol, Any})
                    resp = dispatch(req)
                    println(sock, JSON3.write(resp))
                end
            catch e
                try
                    println(sock, JSON3.write(Dict("status" => "ERROR", "message" => string(e))))
                catch
                end
            finally
                close(sock)
            end
        end
    end
end

if abspath(PROGRAM_FILE) == @__FILE__
    if length(ARGS) >= 1 && ARGS[1] == "--once" && length(ARGS) >= 2
        req = JSON3.read(ARGS[2], Dict{Symbol, Any})
        println(JSON3.write(dispatch(req)))
    else
        start_server()
    end
end
