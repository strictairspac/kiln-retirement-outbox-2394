import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { ReceiptStates } from "../constants/states.js";
import { resultTable } from "../components/common/table.js";
import { poll } from "../hooks/poll.js";
import { submit } from "../hooks/submit.js";
import { el } from "../utils/dom.js";
import { cell, download, time } from "../utils/format.js";

function reviewForm(id, saved) {
  const form = el("form", {id: "review-form"},
    field("复核意见", el("textarea", {name: "note", required: true, minlength: 3, maxlength: 500, rows: 3})),
    errorText(), el("button", {type: "submit"}, "签署复核"));
  submit(form, async values => saved(await api.submitReview(id, {note: values.get("note")})));
  return form;
}

function signature(review) {
  return el("div", {"data-testid": "reviewed", class: "signature"},
    el("strong", {}, `已签署 · ${review.actor}`), el("p", {}, review.note), el("time", {}, time(review.created_at)));
}

function receiptBadge(receipt) {
  return el("span", {class: `status receipt-${receipt.status}`, "data-receipt-state": receipt.status},
    ReceiptStates[receipt.status] || receipt.status);
}

function receiptSummary(receipt) {
  const damaged = receipt.damage_digest || receipt.damage_note;
  const damageDigest = receipt.damage_digest === "missing" ? "原件缺失" : receipt.damage_digest;
  return el("dl", {class: "metrics receipt-facts"},
    el("div", {}, el("dt", {}, "批次号"), el("dd", {}, receipt.batch_no)),
    el("div", {}, el("dt", {}, "签发摘要"), el("dd", {}, el("code", {}, receipt.digest))),
    el("div", {}, el("dt", {}, "签署人 / 时间"), el("dd", {}, `${receipt.signed_by} · ${time(receipt.signed_at)}`)),
    damaged ? el("div", {"data-testid": "damage-digest"}, el("dt", {}, "损坏时摘要"),
      el("dd", {}, el("code", {}, damageDigest || "—")), el("p", {}, receipt.damage_note)) : null,
    receipt.backup_source ? el("div", {"data-testid": "backup-source"},
      el("dt", {}, "备份来源"), el("dd", {}, receipt.backup_source)) : null);
}

function backupForm(runId, refresh) {
  const form = el("form", {id: "restore-form"},
    field("备份批次号", el("input", {name: "batch_no", maxlength: 72, placeholder: "留空则使用签发时备份"}),
      "必须与签发记录一致的批次号。"),
    field("备份凭据内容", el("textarea", {name: "content", rows: 6, spellcheck: "false", placeholder: "留空则使用签发时备份"}),
      "内容摘要必须与签发记录一致，否则不能补回。"),
    errorText(), el("button", {type: "submit"}, "从档案备份补回"));
  submit(form, async values => {
    const batch_no = values.get("batch_no").trim();
    const content = values.get("content").trim();
    const body = {};
    if (batch_no) body.batch_no = batch_no;
    if (content) {
      try {
        body.content = JSON.parse(content);
      } catch {
        throw new Error("备份凭据内容无法解析为 JSON");
      }
    }
    refresh(await api.restoreReceipt(runId, body));
  });
  return form;
}

function receiptSection(run, receipt, user, refresh) {
  const issue = errorText();
  const canRestore = user.role === "operator" || user.role === "reviewer";
  const downloader = el("button", {type: "button", "data-testid": "receipt-download", onclick: async () => {
    downloader.disabled = true;
    issue.textContent = "";
    try {
      await download(await api.downloadReceipt(run.id), `receipt-${run.id}.json`);
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      // Every download re-verifies; refresh the panel either way so damage shows at once.
      try {
        refresh(await api.receipt(run.id));
      } catch {
        downloader.disabled = !receipt.downloadable;
      }
    }
  }}, "下载归档原件（核验）");
  downloader.disabled = !receipt.downloadable;
  if (receipt.status === "repairing") downloader.textContent = "补回中原卷暂不可用";
  const verify = el("button", {type: "button", class: "quiet", "data-testid": "receipt-verify", onclick: async () => {
    verify.disabled = true;
    issue.textContent = "";
    try {
      refresh(await api.verifyReceipt(run.id));
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      verify.disabled = false;
    }
  }}, "重新核验");
  const restoreNote = receipt.status === "corrupted"
    ? el("p", {role: "status", class: "feedback"}, `下载已暂停：${receipt.damage_note || "归档原件校验失败"}。原签字记录仍可查阅。`) : null;
  const repairing = receipt.status === "repairing"
    ? el("p", {role: "status", class: "feedback"}, "归档原件正在补回，暂不可下载；补回完成后自动恢复下载。") : null;
  const outcome = receipt.repair?.status === "failed"
    ? el("p", {role: "alert", class: "feedback"}, "上一次补回失败，可核对备份后重试；重试沿用同一修复记录。") : null;
  const repairs = el("div", {"data-testid": "repair-history"}, receipt.repairs.length ? resultTable(receipt.repairs.map(entry => ({
    状态: entry.status, 损坏摘要: entry.damage_digest, 备份批次: entry.backup_batch,
    备份来源: entry.backup_source, 操作人: entry.actor, 开始: time(entry.started_at),
    完成: time(entry.finished_at),
  }))) : empty("尚无修复记录。"));
  return section("归档凭据",
    el("div", {"data-testid": "receipt-status", class: "stack"}, receiptBadge(receipt)),
    receiptSummary(receipt),
    restoreNote, repairing, outcome,
    el("div", {class: "queue-form"}, downloader, verify),
    issue,
    !receipt.intact && receipt.status === "corrupted" && canRestore ? el("details", {"data-testid": "restore-details"}, el("summary", {}, "补回原卷"),
      el("p", {}, "补回前会校验备份的批次号与凭据内容摘要是否与签发记录一致。"),
      backupForm(run.id, refresh)) : null,
    el("details", {}, el("summary", {}, `修复记录（${receipt.repairs.length}）`), repairs));
}

export async function evidencePage(config, user, route) {
  const runs = (await api.runs()).filter(item => item.status === "done");
  const run = route.id ? await api.run(route.id) : runs[0];
  if (!run?.result) return el("div", {class: "page"},
    pageHeading(config.modules[3], null), empty("成功执行一个批次后可以查看、签核和下载证据。"),
    el("a", {href: "#runs"}, config.modules[2]));

  const review = await api.review(run.id);
  const receipt = review ? await api.receipt(run.id) : null;
  const issue = errorText();
  const button = el("button", {type: "button", onclick: async () => {
    button.disabled = true;
    issue.textContent = "";
    try {
      await download(await api.export(run.id), `evidence-${run.id}.json`);
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }}, "导出证据");
  const signing = el("div", {"data-testid": "signature-zone"});
  const receiptSlot = el("div", {"data-testid": "receipt-zone"});
  const stopPolling = new AbortController();
  let polling = false;
  function rebuild(next) {
    receiptSlot.replaceChildren(next ? receiptSection(run, next, user, rebuild) : empty("签署复核后生成归档凭据。"));
    // While a restore is running, refresh until the worker reports a terminal state.
    // Reset the flag afterwards so a later damage on this page can poll again.
    if (next?.status === "repairing" && !stopPolling.signal.aborted) {
      if (!polling) {
        polling = true;
        poll(checkRepair, stopPolling.signal, 900);
      }
    } else {
      polling = false;
    }
  }
  async function checkRepair() {
    try {
      const next = await api.receipt(run.id);
      rebuild(next);
      return next.status === "repairing";
    } catch {
      return false;
    }
  }
  signing.append(review ? signature(review) : user.role === "reviewer" ?
    reviewForm(run.id, async data => {
      signing.replaceChildren(signature(data));
      try {
        rebuild(await api.receipt(run.id));
      } catch {
        receiptSlot.replaceChildren(empty("归档凭据生成后可在下方核验下载。"));
      }
    }) : empty("待复核员签署。"));
  const options = el("select", {"aria-label": "选择已完成的批次", onchange: event => {
    location.hash = `evidence/${event.target.value}`;
  }}, runs.map(item => el("option", {value: item.id, selected: item.id === run.id}, `#${item.id} ${item.case_title}`)));
  const page = el("div", {class: "page evidence"},
    pageHeading(config.modules[3], run.case_title, button),
    issue, options,
    el("section", {class: "feature evidence-summary"}, el("div", {}, el("h2", {}, "批次判定"), el("p", {}, run.result.summary)),
      el("details", {}, el("summary", {}, "证据摘要"), el("code", {}, run.digest))),
    el("dl", {class: "metrics"}, Object.entries(run.result.metrics).map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, cell(value))))),
    section("业务结果明细", run.result.rows.length ? resultTable(run.result.rows) : empty("此批次无明细。")),
    section("复核签署", signing),
    receiptSlot);
  rebuild(receipt);
  return page;
}
