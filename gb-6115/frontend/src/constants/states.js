export const States = Object.freeze({
  queued: "等待执行", done: "已完成", failed: "执行失败",
});

export const ReceiptStates = Object.freeze({
  active: "在位可下载", corrupted: "校验失败待补回", repairing: "补回中",
});

export const Actions = Object.freeze({
  create_case: "登记资料", enqueue: "提交执行", done: "执行完成", failed: "执行失败", review: "复核签署",
  receipt_archive: "归档凭据", receipt_repair_start: "开始补回",
});
