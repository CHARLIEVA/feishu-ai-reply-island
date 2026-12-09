import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Badge } from '@astryxdesign/core/Badge';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Selector } from '@astryxdesign/core/Selector';
import { SideNav, SideNavItem } from '@astryxdesign/core/SideNav';
import { Switch } from '@astryxdesign/core/Switch';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { TextInput } from '@astryxdesign/core/TextInput';
import { defineTheme, Theme } from '@astryxdesign/core/theme';
import { neutralTheme } from '@astryxdesign/theme-neutral/built';

const layoutStyles = `
  * { box-sizing: border-box; }
  body { margin: 0; }
  .desktop-console { max-width: 1120px; margin-inline: auto; padding: 0 24px 24px; color: var(--color-text-primary); font-family: var(--font-family-body); font-size: 14px; line-height: 1.5; }
  .desktop-console h1, .desktop-console h2, .desktop-console p { margin: 0; }
  .desktop-console h1 { font-size: 26px; line-height: 1.25; font-weight: 700; letter-spacing: -.02em; }
  .desktop-console h2 { font-size: 15px; font-weight: 650; }
  .console-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--color-border); }
  .console-toolbar strong { font-size: 15px; }
  .settings-layout { display: grid; grid-template-columns: 156px minmax(0, 1fr); gap: 22px; align-items: start; }
  .console-nav { position: sticky; top: 16px; margin-top: 19px; width: 100%; min-width: 0; height: auto; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-background-muted); }
  .mobile-nav { display: none; }
  .console-panel { min-width: 0; padding: 19px 0 8px; }
  .page-header { display: flex; align-items: start; justify-content: space-between; gap: 12px; margin-bottom: 17px; }
  .page-header p { margin-top: 5px; color: var(--color-text-secondary); }
  .section-card > h2 { padding: 12px 14px 7px; }
  .setting-row { padding: 10px 14px; }
  .setting-row + .setting-row { border-top: 1px solid var(--color-border); }
  .fields { display: grid; gap: 12px; }
  .key-value, .roster-heading, .panel-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .key-value > :last-child { text-align: end; }
  .roster-section { margin-top: 18px; }
  .roster-heading { margin-bottom: 5px; }
  .roster-controls { display: grid; gap: 10px; padding: 10px 0; }
  .roster-list { max-height: 228px; overflow-y: auto; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-background-card); }
  .roster-row, .empty { padding: 2px 12px; }
  .roster-row small { display: block; margin: -3px 0 7px 28px; }
  .roster-row + .roster-row { border-top: 1px solid var(--color-border); }
  .roster-list .empty { padding-block: 14px; }
  .rule-card { margin-top: 16px; }
  .rule-inputs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .panel-actions { position: sticky; bottom: 0; margin-top: 8px; padding-block: 10px; background: var(--color-background-body); }
  .page-notice { margin-bottom: 14px; }
  .settings-fields { margin: 0; padding: 0; border: 0; min-width: 0; }
  .button-group { display: flex; flex-wrap: wrap; justify-content: end; gap: 8px; }
  .subtle { color: var(--color-text-secondary); font-size: 12px; }
  @media (max-width: 600px) {
    .settings-layout { display: block; }
    .console-nav { display: none; }
    .mobile-nav { display: block; }
    .console-panel { padding-top: 16px; }
    .console-toolbar { gap: 6px; }
  }
`;

const theme = defineTheme({
  name: 'console-daisy-light',
  extends: neutralTheme,
  tokens: {
    '--color-background-body': 'var(--daisy-base-100)',
    '--color-background-surface': 'var(--daisy-base-100)',
    '--color-background-card': 'var(--daisy-base-100)',
    '--color-background-popover': 'var(--daisy-base-100)',
    '--color-background-muted': 'var(--daisy-base-200)',
    '--color-border': 'var(--daisy-base-300)',
    '--color-border-control': 'color-mix(in oklab, var(--daisy-base-content) 42%, var(--daisy-base-100))',
    '--color-text-primary': 'var(--daisy-base-content)',
    '--color-text-secondary': 'color-mix(in oklab, var(--daisy-base-content) 78%, var(--daisy-base-100))',
    '--color-accent': 'var(--daisy-primary)',
    '--color-text-accent': 'var(--daisy-primary)',
    '--color-icon-accent': 'var(--daisy-primary)',
    '--color-accent-muted': 'color-mix(in oklab, var(--daisy-primary) 10%, var(--daisy-base-100))',
    '--color-on-accent': 'var(--daisy-primary-content)',
    '--color-success': 'var(--daisy-success-content)',
    '--color-text-success': 'var(--daisy-success-content)',
    '--color-success-muted': 'color-mix(in oklab, var(--daisy-success) 20%, var(--daisy-base-100))',
    '--color-on-success-muted': 'var(--daisy-success-content)',
    '--color-info': 'var(--daisy-info-content)',
    '--color-info-muted': 'color-mix(in oklab, var(--daisy-info) 16%, var(--daisy-base-100))',
    '--color-on-info-muted': 'var(--daisy-info-content)',
  },
});

const pages = {
  overview: '运行概览',
  models: '模型与密钥',
  monitor: '飞书监听',
  island: '灵动岛',
};
const pageDescriptions = {
  overview: '查看飞书连接、监听状态和最近一次模型调用。',
  models: '设置 API 或本机 Codex CLI。',
  monitor: '选择要监听的群聊，以及哪些人可以触发知识卡片。',
  island: '设置显示屏、悬停摘要和新问题提醒。',
};
const groupScopes = [
  { value: 'recent', label: '最近活跃群聊' },
  { value: 'selected', label: '仅指定群聊' },
  { value: 'except', label: '排除指定群聊' },
];
const senderScopes = [
  { value: 'all', label: '群内所有人' },
  { value: 'selected', label: '仅指定人员' },
  { value: 'except', label: '排除指定人员' },
];
const directScopes = [
  { value: 'off', label: '关闭私聊监听' },
  { value: 'recent', label: '最近活跃私聊' },
  { value: 'selected', label: '仅所选人员的私聊' },
  { value: 'except', label: '排除指定人员的私聊' },
];
const personLists = [
  { value: 'watch', label: '人员监听名单' },
  { value: 'ignore', label: '人员排除名单' },
];
const backends = [{ value: 'openai', label: 'OpenAI API' }, { value: 'codex', label: '本机 Codex CLI' }];
const screens = [
  { value: 'follow_feishu', label: '跟随飞书窗口' },
  { value: 'notch', label: 'Mac 内建屏幕' },
  { value: 'external', label: '外接屏幕' },
];

const live = location.hostname === '127.0.0.1' && location.pathname === '/console';
const options = (entries) => entries.map(({ id, name }) => ({ value: id, label: name }));
const demoGroups = ['项目协作群', '客户反馈群', '团队通知群', '运营同步群'].map((name, index) => ({ id: `oc_${index}`, name }));
const demoPeople = ['林晓', '周宁', '陈然'].map((name, index) => ({ id: `ou_${index}`, name, chat_id: `oc_demo_${index}` }));
const demoState = {
  config: {
    poll_enabled: true, group_scope: 'selected', sender_scope: 'selected', direct_scope: 'off',
    watch_groups: demoGroups.slice(0, 2), watch_people: demoPeople.slice(0, 1),
    ignore_groups: [], ignore_people: [], exclude_chat_ids: [],
    screen_preference: 'follow_feishu', hover_summary: true, auto_popup: true,
  },
  llm: { active: 'openai', openai_model: 'gpt-6.2-sol', base_url: 'https://api.openai.com/v1', openai_configured: true },
  lark: { ok: true },
  listener: { running: true, seeded: true, monitored_chats: 2 },
};
const monitorFields = ['poll_enabled', 'group_scope', 'sender_scope', 'direct_scope', 'watch_groups', 'watch_people', 'ignore_groups', 'ignore_people'];
const islandFields = ['screen_preference', 'hover_summary', 'auto_popup'];
const only = (source, names) => Object.fromEntries(names.map(name => [name, source[name]]));

async function request(path, { body, signal } = {}) {
  const response = await fetch(`/api/console/${path}`, body ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  } : { signal });
  const data = await response.json();
  if (!response.ok || !data.ok) throw new Error(data.error || '本地服务请求失败。');
  return data;
}

function modelDraft(llm) {
  return { backend: llm.active, base_url: llm.base_url, openai_model: llm.openai_model, codex_model: llm.codex_model || '', api_key: '' };
}

function mergeDraft(current, next, edited) {
  return { ...next, ...only(current || next, [...edited]) };
}

function mergeRoster(...lists) {
  const entries = new Map();
  for (const entry of lists.flat()) {
    const previous = entries.get(entry.id);
    entries.set(entry.id, { ...previous, ...entry, chat_id: entry.chat_id || previous?.chat_id });
  }
  return [...entries.values()];
}

function Console() {
  const [page, setPage] = useState(live ? 'overview' : 'monitor');
  const [status, setStatus] = useState(live ? null : demoState);
  const [monitor, setMonitor] = useState(live ? null : only(demoState.config, monitorFields));
  const [island, setIsland] = useState(live ? null : only(demoState.config, islandFields));
  const [model, setModel] = useState(live ? null : modelDraft(demoState.llm));
  const [loadError, setLoadError] = useState('');
  const [syncId, setSyncId] = useState(0);
  const [roster, setRoster] = useState('groups');
  const [personList, setPersonList] = useState('watch');
  const [query, setQuery] = useState('');
  const [catalog, setCatalog] = useState(live ? { groups: [], people: [] } : { groups: demoGroups, people: demoPeople });
  const [rosterStatus, setRosterStatus] = useState('');
  const [rosterNotice, setRosterNotice] = useState('');
  const [rosterRetry, setRosterRetry] = useState(0);
  const [exampleChat, setExampleChat] = useState(live ? '' : 'oc_0');
  const [examplePerson, setExamplePerson] = useState(live ? '' : 'ou_0');
  const [messages, setMessages] = useState({});
  const [busy, setBusy] = useState('');
  const [showKey, setShowKey] = useState(false);
  const edited = useRef({ monitor: new Set(), island: new Set(), models: new Set() });
  const groupFilter = roster === 'people' ? (monitor?.watch_groups || []).map(group => group.id).join(',') : '';

  useEffect(() => {
    if (!live || busy) return;
    const controller = new AbortController();
    async function sync() {
      try {
        const data = await request('status', { signal: controller.signal });
        setStatus(data);
        setMonitor(previous => mergeDraft(previous, only(data.config, monitorFields), edited.current.monitor));
        setIsland(previous => mergeDraft(previous, only(data.config, islandFields), edited.current.island));
        setModel(previous => mergeDraft(previous, modelDraft(data.llm), edited.current.models));
        setLoadError('');
      } catch (error) {
        if (!controller.signal.aborted) setLoadError(error.message);
      }
    }
    sync();
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') sync();
    }, 5000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [syncId, busy]);

  useEffect(() => {
    if (!live || page !== 'monitor') return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setRosterStatus('正在读取飞书名单…');
      setRosterNotice('');
      try {
        const params = new URLSearchParams({ kind: roster, q: query.trim() });
        if (groupFilter) groupFilter.split(',').forEach(id => params.append('group', id));
        const data = await request(`roster?${params}`, { signal: controller.signal });
        setCatalog(previous => ({ ...previous, [roster]: data.items }));
        setRosterNotice(data.notice || '');
        setRosterStatus('');
      } catch (error) {
        if (!controller.signal.aborted) setRosterStatus(error.message);
      }
    }, query ? 260 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [page, roster, query, rosterRetry, groupFilter]);

  function change(setter, section, field, value) {
    edited.current[section].add(field);
    setter(previous => ({ ...previous, [field]: value }));
    setMessages(previous => ({ ...previous, [section]: null }));
  }

  function navigate(next) {
    setPage(next);
    window.scrollTo(0, 0);
  }

  function chooseRoster(next) {
    if (next !== roster) {
      setRoster(next);
      setQuery('');
      setRosterStatus('');
      setRosterNotice('');
    }
  }

  function changeScope(field, value) {
    change(setMonitor, 'monitor', field, value);
    if (value === 'selected' || value === 'except') {
      chooseRoster(field === 'group_scope' ? 'groups' : 'people');
      if (field !== 'group_scope') setPersonList(value === 'except' ? 'ignore' : 'watch');
    }
  }

  async function perform(section, action, success) {
    setBusy(action);
    setMessages(previous => ({ ...previous, [section]: null }));
    try {
      let result;
      if (section === 'models') {
        const body = { backend: model.backend, base_url: model.base_url, api_key: model.api_key,
                       model: model.backend === 'openai' ? model.openai_model : model.codex_model };
        if (live) result = await request(action === 'test' ? 'model/test' : 'model', { body });
        if (action !== 'test') {
          const next = result?.llm || {
            ...status.llm, active: model.backend, base_url: model.base_url, openai_model: model.openai_model,
            codex_model: model.codex_model, openai_configured: true,
          };
          setStatus(result || { ...status, llm: next });
          setModel(modelDraft(next));
          setShowKey(false);
          edited.current.models.clear();
        }
      } else {
        const body = only(section === 'monitor' ? monitor : island, [...edited.current[section]]);
        if (live) result = await request('settings', { body });
        setStatus(result || { ...status, config: { ...status.config, ...body } });
        edited.current[section].clear();
      }
      setMessages(previous => ({ ...previous, [section]: {
        text: typeof success === 'function' ? success(result) : success, error: false,
      } }));
    } catch (error) {
      setMessages(previous => ({ ...previous, [section]: { text: error.message, error: true } }));
    } finally {
      setBusy('');
    }
  }

  const isGroupRoster = roster === 'groups';
  const excluding = isGroupRoster ? monitor?.group_scope === 'except' : personList === 'ignore';
  const rosterField = `${excluding ? 'ignore' : 'watch'}_${isGroupRoster ? 'groups' : 'people'}`;
  const selected = monitor?.[rosterField] || [];
  const currentRoster = live ? catalog[roster] : catalog[roster].filter(entry => entry.name.includes(query.trim()));
  const visibleRoster = [...selected, ...currentRoster.filter(entry => !selected.some(item => item.id === entry.id))];
  const groupOptions = monitor ? mergeRoster(monitor.watch_groups, monitor.ignore_groups, catalog.groups) : [];
  const personOptions = monitor ? mergeRoster(monitor.watch_people, monitor.ignore_people, catalog.people) : [];
  const selectedChat = groupOptions.some(entry => entry.id === exampleChat) || exampleChat === 'private' ? exampleChat : '';
  const selectedPerson = personOptions.find(entry => entry.id === examplePerson);
  let ruleMessage = '';
  if (monitor && selectedChat && selectedPerson) {
    const direct = selectedChat === 'private';
    if (!monitor.poll_enabled) ruleMessage = '自动监听已暂停。';
    else if (direct && monitor.direct_scope === 'off') ruleMessage = '私聊监听已关闭。';
    else if (status?.config.exclude_chat_ids.includes(direct ? selectedPerson.chat_id : selectedChat)) ruleMessage = '此会话已被排除。';
    else if (!direct && monitor.group_scope === 'selected' && !monitor.watch_groups.some(group => group.id === selectedChat)) ruleMessage = '此群未纳入监听。';
    else if (!direct && monitor.group_scope === 'except' && monitor.ignore_groups.some(group => group.id === selectedChat)) ruleMessage = '此群在排除名单中。';
    else if ((direct ? monitor.direct_scope : monitor.sender_scope) === 'selected' && !monitor.watch_people.some(person => person.id === selectedPerson.id)) ruleMessage = '此人未纳入监听。';
    else if ((direct ? monitor.direct_scope : monitor.sender_scope) === 'except' && monitor.ignore_people.some(person => person.id === selectedPerson.id)) ruleMessage = '此人在排除名单中。';
    else if (direct && !selectedPerson.chat_id) ruleMessage = '目前没有找到与此人的私聊会话。';
  }
  const updateRoster = (entry, checked) => {
    change(setMonitor, 'monitor', rosterField, checked ? [...selected, entry] : selected.filter(item => item.id !== entry.id));
  };
  const isApi = model?.backend === 'openai';
  const canApplyModel = model && (!isApi || (model.openai_model.trim() && model.base_url.trim()));
  const listening = status?.config.poll_enabled;
  const listeningLabel = !listening ? '已暂停'
    : status.listener.last_error ? '需要检查'
      : status.listener.running ? (status.listener.seeded ? '监听中' : '正在连接') : '未运行';
  const listeningBadge = status && <Badge variant={listeningLabel === '监听中' ? 'success' : 'neutral'} label={listeningLabel} />;
  const lastCall = status?.last_call;
  const message = messages[page];
  const applyLabel = live ? '保存设置' : '模拟保存';

  return (
    <Theme theme={theme} mode="light">
      <style>{layoutStyles}</style>
      <div className="desktop-console">
        <header className="console-toolbar">
          <strong>灵动岛控制台</strong>
          {!live && <Badge variant="neutral" label="交互原型 · 示例数据" />}
          {live && <Badge variant={loadError ? 'neutral' : 'success'} label={loadError ? '连接中断' : (status ? '本机运行' : '正在连接')} />}
        </header>
        <div className="mobile-nav">
          <TabList aria-label="控制台页面" hasDivider size="sm" value={page} onChange={navigate}>
            {Object.entries(pages).map(([id, label]) => <Tab key={id} value={id} label={label} />)}
          </TabList>
        </div>
        <div className="settings-layout">
          <SideNav aria-label="控制台页面" className="console-nav">
            {Object.entries(pages).map(([id, label]) => (
              <SideNavItem key={id} label={label} isSelected={id === page} onClick={() => navigate(id)} />
            ))}
          </SideNav>
          <main className="console-panel">
            <header className="page-header">
              <div><h1>{pages[page]}</h1><p>{pageDescriptions[page]}</p></div>
              {page === 'monitor' && listeningBadge}
            </header>
            {loadError && <div className="page-notice" role="alert"><Banner status="info" title="无法连接本地服务" description="请确认灵动岛服务正在运行。" /><Button variant="secondary" label="重连" onClick={() => setSyncId(value => value + 1)} /></div>}
            {!status && !loadError && <p role="status" className="subtle">正在读取设置…</p>}

            {status && page === 'overview' && (
              <Card className="section-card" padding={0}>
                <h2>服务状态</h2>
                <div className="setting-row key-value"><span>飞书授权</span><span>{status.lark.user_name && <span className="subtle">{status.lark.user_name}　</span>}<Badge variant={status.lark.ok ? 'success' : 'neutral'} label={status.lark.ok ? '已连接' : '待授权'} /></span></div>
                <div className="setting-row key-value"><span>监听状态</span>{listeningBadge}</div>
                <div className="setting-row key-value"><span>群聊范围</span><span className="subtle">{status.config.group_scope === 'selected' ? `指定 ${status.config.watch_groups.length} 个群` : '最近活跃群聊'}{status.config.group_scope === 'except' && ` · 排除 ${status.config.ignore_groups.length} 个群`}{listening && status.listener.last_poll_at && ` · 已轮询 ${status.listener.monitored_chats} 个会话（${status.listener.last_poll_at}）`}</span></div>
                {listening && status.listener.last_error && <div className="setting-row"><Banner status="info" title="飞书监听需要检查" description={status.listener.last_error} /></div>}
                <div className="setting-row key-value"><span>默认模型</span><span className="subtle">{status.llm.active === 'openai' ? status.llm.openai_model : status.llm.codex_model || 'Codex CLI 默认'}</span></div>
                <div className="setting-row key-value"><span>最近调用</span><span className="subtle">{lastCall ? (lastCall.status === 'partial' ? '上次总结失败' : `${lastCall.model} · ${lastCall.elapsed_ms} ms`) : (live ? '暂无调用记录' : '成功 · 示例')}</span></div>
              </Card>
            )}

            {monitor && page === 'monitor' && (
              <>
                <div inert={busy === 'monitor'}>
                <Card className="section-card" padding={0}>
                  <h2>监听设置</h2>
                  <div className="setting-row"><Switch width="100%" labelSpacing="spread" labelPosition="start" label="自动监听" value={monitor.poll_enabled} onChange={value => change(setMonitor, 'monitor', 'poll_enabled', value)} /></div>
                  <div className="setting-row"><Selector width="100%" label="群聊范围" options={groupScopes} value={monitor.group_scope} onChange={value => changeScope('group_scope', value)} /></div>
                  <div className="setting-row"><Selector width="100%" label="群内触发人" options={senderScopes} value={monitor.sender_scope} onChange={value => changeScope('sender_scope', value)} /></div>
                  <div className="setting-row"><Selector width="100%" label="私聊范围" options={directScopes} value={monitor.direct_scope} onChange={value => changeScope('direct_scope', value)} /></div>
                </Card>

                <section className="roster-section">
                  <div className="roster-heading"><h2>{excluding ? '排除名单' : '指定名单'}</h2><Badge variant="neutral" label={`${excluding ? '已排除' : '已选'} ${selected.length} ${isGroupRoster ? '个群' : '人'}`} /></div>
                  <TabList aria-label="监听名单分类" hasDivider value={roster} onChange={chooseRoster}>
                    <Tab value="groups" label="群聊" /><Tab value="people" label="人员" />
                  </TabList>
                  <div className="roster-controls">
                    {!isGroupRoster && <Selector width="100%" label="编辑名单" options={personLists} value={personList} onChange={setPersonList} />}
                    <TextInput width="100%" isLabelHidden label={isGroupRoster ? '搜索群名' : '搜索姓名'} placeholder={isGroupRoster ? '搜索已加入的飞书群' : '搜索飞书联系人'} value={query} onChange={setQuery} />
                    <p className="subtle">{isGroupRoster
                      ? (excluding ? '监听最近活跃群聊，跳过勾选的群。' : '选择「仅指定群聊」后使用这份名单。')
                      : (excluding ? '群内触发人或私聊范围选了排除模式时，跳过勾选的人。' : '群内触发人或私聊范围选了仅指定人员时，使用这份名单。')}</p>
                    {rosterNotice && <p className="subtle" role="status">{rosterNotice}</p>}
                  </div>
                  <div className="roster-list">
                    {rosterStatus && <div className="roster-row empty" role="status">{rosterStatus} {!rosterStatus.startsWith('正在') && <Button variant="secondary" label="重试" onClick={() => setRosterRetry(value => value + 1)} />}</div>}
                    {!rosterStatus && !visibleRoster.length && <p className="subtle empty">{query ? '没有匹配结果。' : '搜索或添加监听对象。'}</p>}
                    {visibleRoster.map(entry => (
                      <div className="roster-row" key={entry.id}>
                        <CheckboxInput width="100%" label={entry.name} value={selected.some(item => item.id === entry.id)} onChange={checked => updateRoster(entry, checked)} />
                        {entry.detail && <small className="subtle">{entry.detail}</small>}
                      </div>
                    ))}
                  </div>
                </section>

                <Card className="section-card rule-card" padding={0}>
                  <h2>试算触发规则</h2>
                  <div className="setting-row rule-inputs">
                    <Selector width="100%" label="消息来源" placeholder="选择会话" options={options([...groupOptions, { id: 'private', name: '私聊' }])} value={selectedChat} onChange={setExampleChat} />
                    <Selector width="100%" label="发言人" placeholder="选择联系人" options={options(personOptions)} value={selectedPerson?.id || ''} onChange={setExamplePerson} />
                  </div>
                  <div className="setting-row" aria-live="polite">
                    {selectedChat && selectedPerson ? (
                      <Banner status={ruleMessage ? 'info' : 'success'} title={ruleMessage ? '不会触发' : '符合名单规则'} description={ruleMessage || '消息仍需符合提问条件。最近活跃模式按实际轮询范围判断。'} />
                    ) : <p className="subtle">从群聊和人员名单中搜索对象，再选择一个组合进行试算。</p>}
                  </div>
                </Card>
                </div>
                <div className="panel-actions"><span className="subtle" role={message?.error ? 'alert' : 'status'}>{message?.text || ''}</span><Button variant="primary" label={busy === 'monitor' ? '正在保存…' : applyLabel} isDisabled={Boolean(busy) || Boolean(loadError)} onClick={() => perform('monitor', 'monitor', live ? '监听设置已保存。' : '已模拟保存')} /></div>
              </>
            )}

            {model && page === 'models' && (
              <>
                <Card className="section-card" padding={0}>
                  <h2>模型连接</h2>
                  <fieldset className="settings-fields" disabled={Boolean(busy)}>
                    <div className="setting-row"><Selector width="100%" label="调用方式" options={backends} value={model.backend} onChange={value => change(setModel, 'models', 'backend', value)} /></div>
                    {isApi ? (
                      <>
                        <div className="setting-row fields">
                          <TextInput width="100%" label="Base URL" value={model.base_url} onChange={value => change(setModel, 'models', 'base_url', value)} />
                          <TextInput width="100%" label="模型 ID" value={model.openai_model} onChange={value => change(setModel, 'models', 'openai_model', value)} />
                        </div>
                        <div className="setting-row key-value"><div><strong>API Key</strong><p className="subtle">{status.llm.base_url === model.base_url.trim().replace(/\/+$/, '') && status.llm.openai_configured ? '已配置' : '待配置'} · 新 Key 保存至 macOS 钥匙串</p></div><Button variant="secondary" label="输入 Key" aria-expanded={showKey} onClick={() => setShowKey(!showKey)} /></div>
                        {showKey && <div className="setting-row fields"><TextInput width="100%" label="API Key" type="password" autoComplete="off" value={model.api_key} onChange={value => change(setModel, 'models', 'api_key', value)} placeholder={live ? '输入服务商提供的 Key' : '输入演示文本'} /></div>}
                      </>
                    ) : <div className="setting-row"><TextInput width="100%" label="Codex 模型" description={status.llm.codex_available === false ? '未找到本机 Codex CLI。' : '沿用本机 Codex 登录。'} placeholder="使用 CLI 默认模型" value={model.codex_model} onChange={value => change(setModel, 'models', 'codex_model', value)} /></div>}
                  </fieldset>
                </Card>
                <div className="panel-actions model-actions">
                  <p className="subtle" role={message?.error ? 'alert' : 'status'}>{message?.text || (live ? '测试会向当前选中的模型发送一条简短请求。' : '模型测试使用模拟数据。')}</p>
                  <div className="button-group">
                    <Button variant="secondary" label={busy === 'test' ? '正在测试…' : '测试模型'} isDisabled={!canApplyModel || Boolean(busy) || Boolean(loadError)} onClick={() => perform('models', 'test', result => live ? `模型测试通过 · ${result.elapsed_ms} ms` : '模拟通过 · 未发送模型请求')} />
                    <Button variant="primary" label={busy === 'model' ? '正在应用…' : (live ? '应用模型' : '模拟应用')} isDisabled={!canApplyModel || Boolean(busy) || Boolean(loadError)} onClick={() => perform('models', 'model', live ? '模型设置已应用。' : '已模拟应用。')} />
                  </div>
                </div>
              </>
            )}

            {island && page === 'island' && (
              <>
                <Card className="section-card" padding={0} inert={busy === 'island'}>
                  <h2>显示与提醒</h2>
                  <div className="setting-row"><Selector width="100%" label="显示屏" options={screens} value={island.screen_preference} onChange={value => change(setIsland, 'island', 'screen_preference', value)} /></div>
                  <div className="setting-row"><Switch width="100%" labelSpacing="spread" labelPosition="start" label="悬停显示摘要" description="鼠标移出后收起。" value={island.hover_summary} onChange={value => change(setIsland, 'island', 'hover_summary', value)} /></div>
                  <div className="setting-row"><Switch width="100%" labelSpacing="spread" labelPosition="start" label="新问题自动弹出" description="关闭后，仍可点开灵动岛查看最近的卡片。" value={island.auto_popup} onChange={value => change(setIsland, 'island', 'auto_popup', value)} /></div>
                </Card>
                <div className="panel-actions"><span className="subtle" role={message?.error ? 'alert' : 'status'}>{message?.text || ''}</span><Button variant="primary" label={busy === 'island' ? '正在保存…' : applyLabel} isDisabled={Boolean(busy) || Boolean(loadError)} onClick={() => perform('island', 'island', live ? '显示设置已应用。' : '已模拟保存')} /></div>
              </>
            )}
          </main>
        </div>
      </div>
    </Theme>
  );
}

createRoot(document.getElementById('root')).render(<Console />);
