/* Print Quote Forge front end - vanilla JS, no build step. */
(function () {
  "use strict";

  var briefEl = document.getElementById("brief");
  var profileEl = document.getElementById("profile");
  var samplesEl = document.getElementById("samples");
  var stlEl = document.getElementById("stl");
  var modelInfoEl = document.getElementById("modelInfo");
  var quoteBtn = document.getElementById("quoteBtn");
  var clearBtn = document.getElementById("clearBtn");
  var saveBtn = document.getElementById("saveBtn");
  var resultsEl = document.getElementById("results");
  var statusEl = document.getElementById("status");
  var exportRow = document.getElementById("exportRow");
  var stlBase64 = "";
  var stlName = "";

  function esc(value) {
    return String(value === undefined || value === null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function money(value) {
    return "$" + Number(value || 0).toFixed(2);
  }

  function setStatus(message, kind) {
    statusEl.textContent = message || "";
    statusEl.className = "status" + (kind ? " " + kind : "");
  }

  function barClass(score) {
    if (score < 45) return "bar low";
    if (score < 70) return "bar mid";
    return "bar";
  }

  function table(headers, rows) {
    var head = headers
      .map(function (h) { return "<th>" + esc(h) + "</th>"; })
      .join("");
    var body = rows
      .map(function (row) {
        return "<tr>" + row.map(function (cell) { return "<td>" + cell + "</td>"; }).join("") + "</tr>";
      })
      .join("");
    return "<table><thead><tr>" + head + "</tr></thead><tbody>" + body + "</tbody></table>";
  }

  function scorecard(data) {
    var axes = data.axes
      .map(function (axis) {
        return (
          '<div class="axis-row">' +
          '<span class="name">' + esc(axis.label) + " (" + axis.weight + "%)</span>" +
          '<span class="' + barClass(axis.score) + '"><span style="width:' + axis.score + '%"></span></span>' +
          '<span class="val">' + axis.score + "</span>" +
          "</div>"
        );
      })
      .join("");
    var facts = [
      ["Unit price", money(data.costs.unit_price)],
      ["Order total", money(data.costs.order_total)],
      ["Unit cost", money(data.costs.unit_cost)],
      ["Margin per unit", data.costs.margin_per_unit_pct + "%"],
      ["Print time per part", data.plan.print_minutes + " min"],
      ["Material per part", data.plan.total_material_g + " g"],
      ["Layers", data.plan.layers],
      ["Ship date", data.capacity.ship_date],
      ["Due date", data.capacity.due_date || "not stated"]
    ]
      .map(function (row) {
        return "<li><span>" + esc(row[0]) + "</span><b>" + esc(row[1]) + "</b></li>";
      })
      .join("");
    return (
      '<div class="scorecard">' +
      "<div>" +
      '<div class="score-big">' + data.score + '<span class="verdict v-' + esc(data.verdict) + '">' +
      esc(data.verdict_label) + "</span></div>" +
      '<div class="score-meta"><strong>' + esc(data.job.name) + "</strong><br>" +
      esc(data.job.customer || "no customer") + " &middot; " + data.job.quantity + " parts &middot; " +
      esc(data.job.material_label) +
      (data.job.color ? " / " + esc(data.job.color) : "") +
      "<br>" + esc(data.profile_label) + "</div>" +
      "</div>" +
      '<div class="axes">' + axes + "</div>" +
      '<ul class="factlist">' + facts + "</ul>" +
      "</div>"
    );
  }

  function capsBlock(data) {
    if (!data.caps_applied.length) return "";
    var items = data.caps_applied
      .map(function (cap) {
        return "<li><strong>" + esc(cap.axis) + "</strong> capped at " + cap.cap + ": " + esc(cap.reason) + "</li>";
      })
      .join("");
    return '<div class="caps"><h3>Structural caps applied</h3><ul>' + items + "</ul></div>";
  }

  function modelBlock(data) {
    var geometry = data.geometry;
    if (!geometry) return "";
    var dims = (geometry.bbox && geometry.bbox.dims) || [];
    var rows = [
      ["Source", esc(geometry.source || "mesh")],
      ["Size (mm)", dims.map(function (d) { return Number(d).toFixed(1); }).join(" x ")],
      ["Triangles", geometry.triangle_count || 0],
      ["Volume (cm3)", geometry.volume_cm3 || "-"],
      ["Watertight", geometry.watertight ? "yes" : "no (" + (geometry.boundary_edges || 0) + " open edges)"],
      ["Overhang area (mm2)", geometry.overhang_area_mm2 || 0]
    ].map(function (row) {
      return "<tr><td>" + row[0] + "</td><td>" + row[1] + "</td></tr>";
    });
    return (
      '<div class="block"><h3>Model</h3><table><thead><tr><th>Fact</th><th>Value</th></tr></thead>' +
      "<tbody>" + rows.join("") + "</tbody></table></div>"
    );
  }

  function costBlock(data) {
    var costs = data.costs;
    var rows = [
      ["Material", money(costs.material_cost)],
      ["Machine time", money(costs.machine_cost)],
      ["Setup (amortised over " + costs.quantity + ")", money(costs.setup_per_unit)],
      ["Finishing labour", money(costs.labor_cost)],
      ["Packaging", money(costs.packaging_cost)],
      ["Shipping", money(costs.shipping_cost)],
      ["Waste and failures", money(costs.waste_cost)],
      ["Unit cost", money(costs.unit_cost)],
      ["Payment fee", money(costs.payment_fee_amount)],
      ["Margin", money(costs.margin_amount)],
      ["Unit price", money(costs.unit_price)]
    ].map(function (row) {
      return "<tr><td>" + row[0] + "</td><td>" + row[1] + "</td></tr>";
    });
    return (
      '<div class="block"><h3>Cost breakdown per unit</h3><table><thead><tr><th>Line</th><th>Amount</th></tr></thead>' +
      "<tbody>" + rows.join("") + "</tbody></table></div>"
    );
  }

  function ladderBlock(data) {
    var rows = data.ladder.map(function (row) {
      var cells = [
        String(row.quantity),
        money(row.unit_price),
        money(row.order_total),
        row.discount_pct + "%"
      ];
      if (row.current) cells[0] = "<b>" + cells[0] + "</b>";
      return "<tr>" + cells.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>";
    });
    return (
      '<div class="block"><h3>Price ladder</h3><table><thead><tr>' +
      "<th>Quantity</th><th>Unit price</th><th>Order total</th><th>Discount</th></tr></thead><tbody>" +
      rows.join("") + "</tbody></table></div>"
    );
  }

  function capacityBlock(data) {
    var capacity = data.capacity;
    var rows = [
      ["Machine hours needed", capacity.machine_hours_needed],
      ["Queue ahead", capacity.queue_hours + " hours"],
      ["Hours available a day", capacity.available_hours_per_day],
      ["Days of machine time", capacity.days_of_machine_time],
      ["Finishing days", capacity.postprocess_days],
      ["Transit days", capacity.shipping_days],
      ["Ship date", capacity.ship_date],
      ["Due date", capacity.due_date || "not stated"],
      ["Days late", capacity.days_late === null ? "unknown" : capacity.days_late],
      ["Parts per build", capacity.parts_per_build],
      ["Builds needed", capacity.prints_needed]
    ].map(function (row) {
      return "<tr><td>" + esc(row[0]) + "</td><td>" + esc(row[1]) + "</td></tr>";
    });
    return (
      '<div class="block"><h3>Capacity and lead time</h3><table><thead><tr><th>Line</th><th>Value</th></tr></thead>' +
      "<tbody>" + rows.join("") + "</tbody></table></div>"
    );
  }

  function checklistBlock(data) {
    var rows = data.coverage.map(function (row) {
      return (
        "<tr><td>" + esc(row.check) + "</td>" +
        '<td class="status-' + esc(row.status) + '">' + esc(row.status) + "</td>" +
        "<td>" + esc(row.detail) + "</td></tr>"
      );
    });
    return (
      '<div class="block"><h3>Checklist</h3>' +
      "<table><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>" +
      "<tbody>" + rows.join("") + "</tbody></table></div>"
    );
  }

  function findingsBlock(data) {
    if (!data.findings.length) {
      return (
        '<div class="block"><h3>Findings</h3><div class="finding"><p><b>Nothing flagged.</b> ' +
        "This quote holds together: the model prints, the price covers the cost and the date works.</p></div></div>"
      );
    }
    var order = ["critical", "high", "medium", "low"];
    var html = '<div class="block"><h3>Findings (' + data.findings.length + ")</h3>";
    order.forEach(function (severity) {
      var group = data.findings.filter(function (f) { return f.severity === severity; });
      if (!group.length) return;
      html += '<h4 class="sev-head">' + severity + " (" + group.length + ")</h4>";
      group.forEach(function (f) {
        html +=
          '<div class="finding ' + esc(f.severity) + '">' +
          '<h4><span class="tag ' + esc(f.severity) + '">' + esc(f.severity) + "</span>" +
          esc(f.title) + " <span class=\"tag\">" + esc(f.id) + "</span></h4>" +
          (f.evidence ? '<div class="evidence">' + esc(f.evidence) + "</div>" : "") +
          "<p><b>Why it matters:</b> " + esc(f.why) + "</p>" +
          "<p><b>Fix:</b> " + esc(f.fix) + "</p>" +
          "</div>";
      });
    });
    return html + "</div>";
  }

  function render(data) {
    resultsEl.innerHTML =
      scorecard(data) +
      capsBlock(data) +
      findingsBlock(data) +
      modelBlock(data) +
      costBlock(data) +
      ladderBlock(data) +
      capacityBlock(data) +
      checklistBlock(data);
    exportRow.classList.remove("hidden");
    setStatus(
      "Quote ready: " + data.findings.length + " findings, score " + data.score +
      ", unit price " + money(data.costs.unit_price) + ".",
      "ok"
    );
  }

  function body(extra) {
    var payload = {
      brief: briefEl.value,
      profile: profileEl.value,
      stl_base64: stlBase64,
      stl_name: stlName
    };
    if (extra) {
      Object.keys(extra).forEach(function (key) { payload[key] = extra[key]; });
    }
    return payload;
  }

  function quote() {
    if (!briefEl.value.trim()) {
      setStatus("Paste a job brief first, or load a sample.", "err");
      return;
    }
    quoteBtn.disabled = true;
    setStatus("Quoting...");
    fetch("/api/quote", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body())
    })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (data.error) {
          setStatus(data.error, "err");
          return;
        }
        render(data);
      })
      .catch(function (error) {
        setStatus("Request failed: " + error, "err");
      })
      .finally(function () { quoteBtn.disabled = false; });
  }

  function download(format) {
    if (!briefEl.value.trim()) return;
    fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body({ format: format }))
    })
      .then(function (response) { return response.text(); })
      .then(function (text) {
        var names = {
          md: "print-quote.md",
          json: "print-quote.json",
          findings_csv: "print-findings.csv",
          cost_csv: "print-cost-lines.csv",
          ladder_csv: "print-price-ladder.csv",
          card: "bench-job-card.txt"
        };
        var blob = new Blob([text], { type: "text/plain;charset=utf-8" });
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = names[format] || "print-quote.txt";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
      });
  }

  function saveQuote() {
    if (!briefEl.value.trim()) return;
    fetch("/api/quotes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body())
    })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (data.error) {
          setStatus(data.error, "err");
          return;
        }
        setStatus("Saved quote #" + data.id + " to the local log.", "ok");
      });
  }

  function showModel(summary) {
    if (!summary) {
      modelInfoEl.textContent = "No model loaded. The quote will use the dimensions in the [Part] block.";
      return;
    }
    var dims = (summary.bbox && summary.bbox.dims) || [];
    modelInfoEl.textContent =
      stlName + ": " + dims.map(function (d) { return Number(d).toFixed(1); }).join(" x ") + " mm, " +
      summary.triangle_count + " triangles, " +
      (summary.watertight ? "watertight" : summary.boundary_edges + " open edges") + ".";
  }

  stlEl.addEventListener("change", function () {
    var file = stlEl.files && stlEl.files[0];
    if (!file) return;
    stlName = file.name;
    var reader = new FileReader();
    reader.onload = function () {
      var result = String(reader.result || "");
      stlBase64 = result.indexOf(",") >= 0 ? result.split(",")[1] : result;
      fetch("/api/mesh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stl_base64: stlBase64, stl_name: stlName })
      })
        .then(function (response) { return response.json(); })
        .then(function (data) {
          if (data.error) {
            setStatus(data.error, "err");
            return;
          }
          showModel(data);
          setStatus("Model loaded: " + stlName, "ok");
        });
    };
    reader.readAsDataURL(file);
  });

  quoteBtn.addEventListener("click", quote);
  saveBtn.addEventListener("click", saveQuote);
  clearBtn.addEventListener("click", function () {
    briefEl.value = "";
    stlBase64 = "";
    stlName = "";
    stlEl.value = "";
    exportRow.classList.add("hidden");
    showModel(null);
    resultsEl.innerHTML =
      '<div class="empty"><h2>No quote yet</h2><p>Load a model, paste the brief and press ' +
      "<strong>Quote this job</strong>.</p></div>";
    setStatus("");
  });

  Array.prototype.forEach.call(document.querySelectorAll(".dl"), function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      download(link.getAttribute("data-format"));
    });
  });

  samplesEl.addEventListener("change", function () {
    var id = samplesEl.value;
    if (!id) return;
    fetch("/api/samples/" + encodeURIComponent(id))
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (!data.brief) return;
        briefEl.value = data.brief;
        stlBase64 = data.stl_base64 || "";
        stlName = data.title || id;
        showModel(data.mesh);
        setStatus("Loaded sample: " + data.title, "ok");
      });
  });

  fetch("/api/profiles")
    .then(function (response) { return response.json(); })
    .then(function (profiles) {
      profileEl.innerHTML = profiles
        .map(function (p) { return '<option value="' + esc(p.key) + '">' + esc(p.label) + "</option>"; })
        .join("");
    });

  fetch("/api/samples")
    .then(function (response) { return response.json(); })
    .then(function (samples) {
      samples.forEach(function (sample) {
        var option = document.createElement("option");
        option.value = sample.id;
        option.textContent = sample.title + " - " + sample.summary;
        samplesEl.appendChild(option);
      });
    });
})();
