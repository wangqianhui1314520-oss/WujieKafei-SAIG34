/* 界面组件层：下一步行动条、带编号的分区、入口流程。视图只管数据，页面结构统一在这里。 */
'use strict';
(function (W) {
  var h = W.h;

  function actionEl(action) {
    if (!action) return null;
    if (action.href) return h('a', { class: 'btn btn-small primary', href: action.href }, action.label, W.icon('arrow'));
    return h('button', { type: 'button', class: 'btn btn-small primary', onclick: action.onClick }, action.label, W.icon('arrow'));
  }

  // 下一步：一句话说清现在该做什么，可选一个动作。
  // 动作只跳转页面或把焦点移到对应控件，不直接触发计时、排班、恢复数据这类有副作用的操作。
  W.setNext = function (slot, spec) {
    W.clear(slot);
    if (spec && spec.text) {
      slot.appendChild(h('p', { class: 'nextbar' }, W.icon('arrow'), h('span', null, spec.text), actionEl(spec.action)));
    }
    return slot;
  };
  W.nextSlot = function (spec) { return W.setNext(h('div', { class: 'nextslot' }), spec); };

  // 分区：统一的卡片 + h2 标题，可带步骤编号和备注；focusable 时标题可被程序聚焦（跳转后落焦点）
  W.section = function (title, opts) {
    var o = opts || {};
    var id = o.id || W.id('sec');
    return h('section', { class: 'card' + (o.class ? ' ' + o.class : ''), 'aria-labelledby': id },
      h('h2', { id: id, tabindex: o.focusable ? '-1' : null },
        o.step ? h('span', { class: 'stepno' }, h('span', { 'aria-hidden': 'true' }, String(o.step)),
          h('span', { class: 'sr-only' }, '第 ' + o.step + ' 步：')) : null,
        title,
        o.note ? h('span', { class: 'meta' }, o.note) : null));
  };

  // 入口流程：把一种身份的使用步骤压成一行
  W.entryFlow = function (steps) {
    return h('span', { class: 'entry-flow' }, steps.map(function (s, i) {
      return h('span', null, i ? h('span', { class: 'flow-arrow', 'aria-hidden': 'true' }, ' → ') : null, s);
    }));
  };
})(window.W);
