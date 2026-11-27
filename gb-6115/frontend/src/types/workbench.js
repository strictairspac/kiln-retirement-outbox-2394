/**
 * @typedef {{id:number, code:string, title:string, description:string, payload:Object, created_by:string}} Case
 * @typedef {{id:number, case_id:number, case_title:string, status:string, parameter:number, result:Object|null}} Run
 * @typedef {{run_id:number, actor:string, note:string, created_at:number}} Review
 * @typedef {{id:number, run_id:number, damage_digest:string, backup_batch:string, backup_digest:string, backup_source:string, status:string, actor:string, started_at:number, finished_at:number|null}} Repair
 * @typedef {{run_id:number, batch_no:string, digest:string, signed_by:string, signed_at:number, status:string, intact:boolean, actual_digest:string, damage_digest:string|null, damage_note:string|null, damage_at:number|null, backup_source:string|null, downloadable:boolean, repair:Repair|null, repairs:Repair[]}} Receipt
 */

/** Reject a malformed configuration before rendering its navigation. */
export function validateConfig(config) {
  if (!config || !Array.isArray(config.modules) || config.modules.length !== 4 ||
      !Number.isInteger(config.default_parameter) || !config.title) {
    throw new Error("工作台配置不完整");
  }
  return config;
}
