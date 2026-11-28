/** @typedef {{id:number, title:string, payload:object, author:string}} BusinessCase */
/** @typedef {{id:number, case_id:number, status:'queued'|'running'|'complete'|'failed'}} Run */
/** @typedef {{id:number, run_id:number, digest:string, report:{summary:string, metrics:object, sections:Array}}} Evidence */
/** @typedef {{segment_id:string, film_id:string, source_start_minute:number, source_end_minute:number, broadcast_starts_at:string, broadcast_ends_at:string}} MontageSegment */
/** @typedef {{id:number, version:number, digest:string, segments:MontageSegment[], evaluation:object, approval:object|null, release:object|null, publishable:boolean}} MontageCut */
/** @typedef {{id:number, title:string, territory:string, medium:string, rights:object[], cuts:MontageCut[], status:'ready'|'blocked'|'empty', blocked_segment_ids:string[]}} MontageProgramme */
/** @typedef {{id:number, cut_id:number, programme_id:number, receipt:string, status:string, basis:object, cut_version:number}} MontageRelease */
