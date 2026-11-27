import type { MessageKey } from './messages';

// Known labels on the existing Demo wire format. IDs and business data stay intact.
const labels: Partial<Record<string, MessageKey>> = {
  '已收货': 'received', '待收货': 'pending', '逾期': 'overdue',
  '低于安全库存': 'belowSafety', '达到补货点': 'reorderReached', '正常': 'inventoryNormal',
  '晚于承诺交期': 'lateEta', '预计到达日已过': 'elapsedEta', '采购单已逾期': 'overdueReason',
  '伺服电机': 'servo', '工业控制板': 'board', '精密轴承': 'bearing',
  '接近传感器': 'sensor', '工业连接器': 'connector', '弹性联轴器': 'coupling', '气动阀组': 'valve',
  '控制板': 'legacyBoard', '轴承': 'legacyBearing',
  '上海': 'shanghai', '苏州': 'suzhou', '深圳': 'shenzhen',
  '德国 · 汉堡': 'hamburg', '日本 · 大阪': 'osaka', '马来西亚 · 槟城': 'penang',
  '中国 · 苏州': 'suzhouLocation', '中国台湾 · 台北': 'taipei',
  '该 SKU 没有需求历史': 'missingHistory', '该事件没有匹配的未完成订单': 'noMatchingOrder',
  '加急采购可降低缺货风险，但需要确认产能和额外费用。': 'expediteAdvice',
  '跨仓调拨可利用现有库存，但需核对调拨时效及调出仓的安全库存。': 'transferAdvice',
  '合并各仓库存，以近 30 日平均需求推演；缺货需求按当日未履约处理。费用按新增未履约量 × 最低历史采购单价 × 25% 估算加急溢价（USD）。': 'scenarioAssumptions',
};

type Translate = (key: MessageKey, params?: Record<string, string>) => string;
export function demoKey(value: string): MessageKey | undefined;
export function demoKey(value: string, fallback: MessageKey): MessageKey;
export function demoKey(value: string, fallback?: MessageKey) {
  return (Object.hasOwn(labels, value) ? labels[value] : undefined) ?? fallback;
}

export const receivedStatus = '已收货';


export function demoLabel(t: Translate, value: string, fallback?: MessageKey) {
  const key = demoKey(value) ?? fallback;
  return key ? t(key) : value;
}

export function demoRisk(t: Translate, value: string) {
  const po = /^采购单 #(\d+)(?: · (.+)| (已逾期))$/.exec(value);
  if (po) return [t('orderReference', {id: po[1]}), ...(po[2]?.split(' · ') ?? ['采购单已逾期'])
    .map(reason => demoLabel(t, reason, 'followUp'))].join(' · ');
  const fields = value.split(' · ');
  if (fields.length === 3) {
    const [warehouse, sku, warning] = fields;
    return [demoLabel(t, warehouse), sku, demoLabel(t, warning, 'followUp')].join(' · ');
  }
  return t('followUp');
}
