import {heading, panel} from '../components/common/heading.js';
import {records} from '../components/common/records.js';
import {topic} from '../constants/project.js';
import {date, esc} from '../utils/dom.js';

const statusLabel = status => ({ready: '可发布', blocked: '卡住发布', empty: '待登记'}[status] || status);

function statusBadge(status) {
  const state = status === 'ready' ? 'complete' : status === 'blocked' ? 'failed' : '';
  return `<span class="status" data-state="${state}">${esc(statusLabel(status))}</span>`;
}

function segmentTable(segments, empty) {
  return records(['片段','影片','原片分钟','播出时段','授权依据','状态'],
    segments.map(row=>[
      esc(row.segment_id),
      esc(row.film_id),
      esc(`${row.source_start_minute}–${row.source_end_minute}`),
      esc(`${row.broadcast_starts_at} → ${row.broadcast_ends_at}`),
      esc((row.rights || []).map(x=>`${x.right_id}（${x.minutes} 分钟）`).join('、') || '—'),
      statusBadge(row.blocked_minutes ? 'blocked' : 'ready'),
    ]), empty);
}

function basisPanel(basis) {
  if (!basis) return '<p class="empty">该回执未记录授权依据。</p>';
  return segmentTable(basis.segments || [], '该回执没有片段记录。');
}

function cutActions(cut, role) {
  if (role === 'reviewer' && !cut.approval) {
    return `<button type="button" class="approve" data-cut="${cut.id}">核准该版本</button>`;
  }
  if (role === 'operator' && cut.approval && cut.evaluation.status === 'ready') {
    return cut.release
      ? `<span class="note">已发布 ${esc(cut.release.receipt.slice(0, 10))}</span>`
      : `<button type="button" class="release" data-cut="${cut.id}">发布该版本</button>`;
  }
  return '';
}

function programmePage(state, identity) {
  const programmes = state.montages || [];
  const releases = state.montageReleases || [];
  const selected = state.montageDetail
    || programmes.find(row=>row.id===identity) || programmes[0];
  const role = state.session.role;
  const index = programmes.map(row=>[
    `<a href="#montages/${row.id}" ${row.id===selected?.id?'aria-current="true"':''}>${esc(row.title)}</a>`,
    esc(row.territory),
    esc(row.medium),
    statusBadge(row.status),
    esc(date(row.created_at)),
  ]);
  const createButton = role==='operator' && !programmes.length
    ? '<button type="button" id="seed-montage">载入演示串映</button>' : '';
  if (!selected) {
    return heading(topic.modules[4], '尚未登记开幕串映节目；加载演示串映可查看片段授权依据和卡住发布的位置。', createButton)
      + '<p class="empty">经办员导入片段与串映授权后，这里会列出每个剪辑版本的授权依据和卡住发布的位置。</p>';
  }
  const latest = selected.cuts[selected.cuts.length - 1];
  const evaluation = latest?.evaluation;
  const cutTable = selected.cuts.map(cut=>[
    esc(`v${cut.version}`),
    esc(cut.digest.slice(0, 12)),
    esc(cut.approval ? `已核准 · ${cut.approval.actor}` : '待核准'),
    cut.release ? `已发布 · ${esc(cut.release.receipt.slice(0, 12))}` : '未发布',
    statusBadge(cut.evaluation.status),
    cutActions(cut, role) || '—',
  ]);
  const blockers = evaluation?.sections?.find(x=>x.title === '阻塞分钟明细')?.rows || [];
  const programmeReleases = releases.filter(row=>row.programme_id === selected.id);
  const releaseBlocks = programmeReleases.length ? programmeReleases.map(row=>
    `<details class="basis"><summary>v${esc(row.cut_version)} · 回执 ${esc(row.receipt)} · ${esc(date(row.created_at))}</summary>
      <p class="note">授权依据按发布时的核对结果存档，后续补权不会改写该回执。</p>
      ${basisPanel(row.basis)}</details>`).join('')
    : '<p class="empty">该节目还没有发布回执。</p>';
  return `${heading(topic.modules[4],
    '逐播出分钟核对原片分钟与播出时刻是否落在同一份串映授权内；已发布剪辑的授权依据可按版本追溯。', createButton)}
    <div class="spread"><section aria-label="串映节目目录">${records(
      ['节目','地域','媒介','最新版本','登记时间'], index, '尚未登记开幕串映节目。')}</section>
      <aside class="brief"><h2>${esc(selected.title)}</h2>
        <dl><dt>地域</dt><dd>${esc(selected.territory)}</dd>
        <dt>媒介</dt><dd>${esc(selected.medium)}</dd>
        <dt>最新状态</dt><dd>${statusBadge(selected.status)}</dd>
        <dt>卡住片段</dt><dd>${selected.blocked_segment_ids.length ? esc(selected.blocked_segment_ids.join('、')) : '无'}</dd>
        <dt>授权窗口</dt><dd>${esc(selected.rights.length)}</dd></dl></aside></div>
    ${evaluation ? panel('最新剪辑逐片段授权依据', segmentTable(evaluation.segments, '尚无剪辑版本。')) : ''}
    ${evaluation ? panel('卡住发布的片段与分钟', records(
      ['片段','影片','播出时刻','原片分钟','原因','相关授权'],
      blockers.map(row=>[esc(row['片段编号']), esc(row['影片编号']), esc(row['播出时刻']),
        esc(row['原片分钟']), esc(row['原因']), esc(row['相关授权'])]),
      '最新剪辑的所有播出分钟都落在同一份授权内。')) : ''}
    ${panel('剪辑版本', records(['版本','指纹','核准','发布','授权状态','操作'],
      cutTable, '尚无剪辑版本。'))}
    ${panel('已发布剪辑的授权依据', releaseBlocks)}`;
}

export function montagesPage(state, identity) {
  return programmePage(state, identity);
}

export function bindMontages(state, api, update, fail) {
  const seed = document.getElementById('seed-montage');
  seed?.addEventListener('click', async()=>{
    seed.disabled = true;
    try {
      const sample = state.montageSpec?.sample;
      if (!sample) throw new Error('未取到串映样例。');
      const programme = await api('/montages', {method:'POST', data:{payload:sample}});
      location.hash = `montages/${programme.id}`;
    } catch (error) { fail(error); seed.disabled = false; }
  });
  document.querySelectorAll('button.approve').forEach(button=>{
    button.addEventListener('click', async()=>{
      button.disabled = true;
      try {
        await api(`/montages/cuts/${button.dataset.cut}/approval`, {
          method:'POST', data:{note:'核对逐分钟授权映射后核准该剪辑版本。'}});
        await update();
      } catch (error) { fail(error); button.disabled = false; }
    });
  });
  document.querySelectorAll('button.release').forEach(button=>{
    button.addEventListener('click', async()=>{
      button.disabled = true;
      try {
        await api(`/montages/cuts/${button.dataset.cut}/release`, {
          method:'POST', data:{idempotency_key:`cut-${button.dataset.cut}`}});
        await update();
      } catch (error) { fail(error); button.disabled = false; }
    });
  });
}
