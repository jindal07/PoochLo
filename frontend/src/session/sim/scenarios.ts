import type { Lang, ServerEvent, Source } from '../../protocol'

// SIMULATED conversations. Every value here (transcripts, latencies, stock
// counts, work-order numbers) is scripted for design review and is shown under
// a SIMULATED banner. Nothing in this file is a measurement.

export type ScenarioId = 'e47' | 'tamil' | 'marathi' | 'debrief' | 'bargetest'

export type Step =
  | { k: 'user'; text: string; lang: Lang; ms: number; mark?: string; skipIfTouched?: boolean }
  | {
      k: 'agent'
      text: string
      lang: Lang
      ttfa: number
      mark?: string
      /** Cut the answer after this many words, as if the technician spoke over it. */
      bargeAfterWords?: number
      bargeLocalMs?: number
      bargeServerMs?: number
    }
  | { k: 'tool'; name: string; args: Record<string, unknown>; ms: number; summary: string; mark?: string }
  | { k: 'ev'; ev: ServerEvent }
  | { k: 'wait'; ms: number }
  | { k: 'mark'; label: string }

export interface Scenario {
  id: ScenarioId
  label: string
  lang: Lang
  steps: Step[]
}

const manual62: Source = {
  id: 'arkon-6.2',
  docType: 'manual',
  doc: 'Arkon AC-75 manual',
  section: '6.2 Discharge over-temperature (E-47)',
  snippet:
    'E-47 trips when discharge temperature exceeds 110 °C. If the fault returns within a week of cleaning the cooler, inspect the cooling fan motor bearing (BRG-6205) for noise or play.',
  hazard: 'electrical',
  approved: true,
  score: 0.91,
}

const whatsapp14Nov: Source = {
  id: 'wa-2026-11-14',
  docType: 'chat',
  doc: 'Line 3 shift group',
  date: '14 Nov 2026',
  sender: 'Ramesh',
  snippet:
    'C2 pe E-47 phir aaya. Fins saaf karne se 4 din chala bas. Asli problem fan motor ka bearing tha, 6205 badla, 45 min lage.',
  hazard: 'none',
  approved: true,
  score: 0.87,
}

const lotoSop: Source = {
  id: 'loto-sop-hi',
  docType: 'sop',
  doc: 'LOTO SOP (हिंदी)',
  section: '3. Isolation और tagging',
  date: 'Rev. Oct 2026',
  snippet: 'काम शुरू करने से पहले main isolator बंद करें, अपना ताला और tag लगाएँ, और zero energy की जाँच करें।',
  hazard: 'none',
  approved: true,
  score: 0.74,
}

const cncManual: Source = {
  id: 'cnc3-4.3',
  docType: 'manual',
  doc: 'CNC-3 manual',
  section: '4.3 Spindle alarm SP-21',
  snippet: 'SP-21 indicates spindle drive overload. Stop the spindle, check coolant level and tool load before reset.',
  hazard: 'none',
  approved: true,
  score: 0.89,
}

const conveyorManual: Source = {
  id: 'cv-3.1',
  docType: 'manual',
  doc: 'Conveyor manual',
  section: '3.1 Belt tracking',
  snippet: 'Adjust the tail pulley tracking bolt a quarter turn at a time, then run the belt for two minutes before adjusting again.',
  hazard: 'none',
  approved: true,
  score: 0.9,
}

const whatsapp9Nov: Source = {
  id: 'wa-2026-11-09',
  docType: 'chat',
  doc: 'Line 3 shift group',
  date: '9 Nov 2026',
  sender: 'Patil sir',
  snippet: 'CV-L3 belt ek side ja raha ho to tail pulley ka bolt sirf paav chakkar ghumao, zyada nahi. Do minute chala ke dekho.',
  hazard: 'none',
  approved: true,
  score: 0.82,
}

const proposeItems = (qty: number) => [
  { kind: 'create_work_order' as const, label: 'Work order', detail: 'C2 · E-47 · cooling fan motor bearing' },
  { kind: 'reserve_part' as const, label: 'Reserve part', detail: `BRG-6205 × ${qty}` },
]

const e47: Scenario = {
  id: 'e47',
  label: 'C2 · E-47 (हिंदी)',
  lang: 'hi',
  steps: [
    { k: 'ev', ev: { type: 'camera_read', assetId: 'C2', faultCode: 'E-47' } },
    { k: 'ev', ev: { type: 'asset', assetId: 'C2', name: 'Arkon AC-75', faultCode: 'E-47' } },
    { k: 'user', text: 'यह E-47 फिर आ गया, क्या करूँ?', lang: 'hi', ms: 1900, mark: 'listening' },
    {
      k: 'tool',
      name: 'get_asset_history',
      args: { asset_id: 'C2', fault_code: 'E-47', days: 60 },
      ms: 420,
      summary: '2 work orders, last closed 4 days ago',
      mark: 'thinking',
    },
    {
      k: 'tool',
      name: 'search_knowledge',
      args: { query: 'E-47 discharge over-temperature', asset_id: 'C2' },
      ms: 380,
      summary: '3 sources',
    },
    { k: 'ev', ev: { type: 'sources', turnId: 'a1', sources: [manual62, whatsapp14Nov, lotoSop] } },
    { k: 'ev', ev: { type: 'loto', assetId: 'C2', status: 'required' } },
    {
      k: 'agent',
      text: 'C2 पर E-47 दिख रहा है, सही? यह चार दिन पहले भी आया था, तब cooler fins साफ़ किए गए थे। Manual section 6.2 और 14 नवंबर के WhatsApp message के हिसाब से असली वजह cooling fan motor का bearing हो सकता है। पहले बताइए, lockout-tagout हो गया?',
      lang: 'hi',
      ttfa: 640,
      mark: 'loto',
    },
    { k: 'user', text: 'हाँ, LOTO हो गया।', lang: 'hi', ms: 1300 },
    { k: 'tool', name: 'confirm_loto', args: { asset_id: 'C2', confirmed: true }, ms: 160, summary: 'Recorded' },
    { k: 'ev', ev: { type: 'loto', assetId: 'C2', status: 'confirmed' } },
    {
      k: 'agent',
      text: 'ठीक है। पहले fan guard के चार bolt खोलिए। फिर motor shaft को हाथ से घुमाकर देखिए, अगर खड़खड़ाहट या ढीलापन महसूस हो तो bearing बदलना होगा।',
      lang: 'hi',
      ttfa: 580,
      mark: 'speaking',
      bargeAfterWords: 13,
      bargeLocalMs: 120,
      bargeServerMs: 410,
    },
    { k: 'mark', label: 'interrupted' },
    { k: 'user', text: 'रुको — bearing stock में है?', lang: 'hi', ms: 1500 },
    { k: 'tool', name: 'check_part_stock', args: { part_code: 'BRG-6205' }, ms: 520, summary: '3 in stock' },
    {
      k: 'ev',
      ev: {
        type: 'action_proposed',
        pendingId: 'sim-p1',
        readback: 'C2 के लिए work order, fault E-47, और BRG-6205 के दो piece reserve।',
        items: proposeItems(2),
        expiresInS: 180,
      },
    },
    {
      k: 'agent',
      text: 'BRG-6205 के तीन piece store में हैं। C2 के लिए work order बनाकर दो bearing reserve कर दूँ?',
      lang: 'hi',
      ttfa: 610,
    },
    { k: 'user', text: 'नहीं, quantity एक।', lang: 'hi', ms: 1300, skipIfTouched: true },
    { k: 'ev', ev: { type: 'action_cancelled', pendingId: 'sim-p1', reason: 'superseded' } },
    {
      k: 'ev',
      ev: {
        type: 'action_proposed',
        pendingId: 'sim-p2',
        readback: 'C2 के लिए work order, fault E-4-7, और BRG-6-2-0-5 का एक piece reserve।',
        items: proposeItems(1),
        expiresInS: 180,
      },
    },
    {
      k: 'agent',
      text: 'ठीक है। C2, fault E-4-7 के लिए work order, और BRG-6-2-0-5 का एक piece reserve। पक्का करूँ?',
      lang: 'hi',
      ttfa: 560,
      mark: 'proposed',
    },
    { k: 'user', text: 'हाँ।', lang: 'hi', ms: 800, skipIfTouched: true },
    { k: 'tool', name: 'confirm_action', args: { pending_id: 'sim-p2' }, ms: 690, summary: 'Work order created' },
    {
      k: 'ev',
      ev: {
        type: 'action_executed',
        pendingId: 'sim-p2',
        cmmsId: 'SIM-1047',
        summary: 'Work order created and BRG-6205 × 1 reserved',
      },
    },
    {
      k: 'agent',
      text: 'हो गया। Work order बन गया और एक bearing reserve है।',
      lang: 'hi',
      ttfa: 540,
      mark: 'executed',
    },
  ],
}

const tamil: Scenario = {
  id: 'tamil',
  label: 'CNC-3 · SP-21 (தமிழ்)',
  lang: 'ta',
  steps: [
    { k: 'ev', ev: { type: 'asset', assetId: 'CNC-3', name: 'Vertical machining centre', faultCode: 'SP-21' } },
    { k: 'user', text: 'CNC-3-ல SP-21 alarm வருது, என்ன பண்ணணும்?', lang: 'ta', ms: 2000 },
    {
      k: 'tool',
      name: 'search_knowledge',
      args: { query: 'SP-21 spindle alarm', asset_id: 'CNC-3', language: 'ta' },
      ms: 400,
      summary: '1 source',
    },
    { k: 'ev', ev: { type: 'sources', turnId: 'a1', sources: [cncManual] } },
    {
      k: 'agent',
      text: 'CNC-3 manual பிரிவு 4.3-ன்படி, SP-21 என்பது spindle drive overload. முதலில் spindle-ஐ நிறுத்தி, coolant level-ஐ சரிபார்க்கவும். மேலும் விவரம் வேண்டுமா?',
      lang: 'ta',
      ttfa: 710,
      mark: 'tamil',
    },
  ],
}

const marathi: Scenario = {
  id: 'marathi',
  label: 'CV-L3 · belt (मराठी)',
  lang: 'mr',
  steps: [
    { k: 'ev', ev: { type: 'asset', assetId: 'CV-L3', name: 'Line 3 conveyor' } },
    { k: 'user', text: 'CV-L3 चा belt एका बाजूला सरकतोय, काय करू?', lang: 'mr', ms: 2000 },
    {
      k: 'tool',
      name: 'search_knowledge',
      args: { query: 'conveyor belt tracking', asset_id: 'CV-L3', language: 'mr' },
      ms: 360,
      summary: '2 sources',
    },
    { k: 'ev', ev: { type: 'sources', turnId: 'a1', sources: [conveyorManual, whatsapp9Nov] } },
    {
      k: 'agent',
      text: 'Conveyor manual च्या section 3.1 आणि 9 नोव्हेंबरच्या WhatsApp message नुसार, आधी tail pulley चा tracking bolt पाव फेरा फिरवा आणि दोन मिनिटं belt चालवून पाहा. अजून माहिती हवी का?',
      lang: 'mr',
      ttfa: 590,
      mark: 'marathi',
    },
  ],
}

const debrief: Scenario = {
  id: 'debrief',
  label: 'Debrief (हिंदी)',
  lang: 'hi',
  steps: [
    { k: 'ev', ev: { type: 'asset', assetId: 'C2', name: 'Arkon AC-75', faultCode: 'E-47' } },
    { k: 'user', text: 'काम हो गया।', lang: 'hi', ms: 900 },
    { k: 'tool', name: 'start_debrief', args: { work_order_id: 'SIM-1047' }, ms: 140, summary: 'Debrief started' },
    {
      k: 'agent',
      text: 'बढ़िया। एक line में बताइए: वजह क्या थी, क्या किया, कितना समय लगा, और कोई tip?',
      lang: 'hi',
      ttfa: 520,
    },
    { k: 'ev', ev: { type: 'debrief', state: 'started', workOrderId: 'SIM-1047', seconds: 20 } },
    {
      k: 'user',
      text: 'Cooling fan motor का bearing घिस गया था। BRG-6205 बदला, पैंतालीस मिनट लगे। Tip यह है कि fins साफ़ करने से पहले fan को हाथ से घुमाकर आवाज़ सुन लो।',
      lang: 'hi',
      ms: 7000,
      mark: 'debrief',
    },
    {
      k: 'tool',
      name: 'save_fix_note',
      args: { work_order_id: 'SIM-1047', minutes: 45, language: 'hi' },
      ms: 900,
      summary: 'Saved, pending approval',
    },
    {
      k: 'ev',
      ev: {
        type: 'debrief',
        state: 'saved',
        note: {
          id: 'sim-note-1',
          workOrderId: 'SIM-1047',
          assetId: 'C2',
          faultCode: 'E-47',
          cause: 'Cooling fan motor bearing worn',
          action: 'Replaced bearing BRG-6205 on the cooling fan motor',
          parts: ['BRG-6205 × 1'],
          minutes: 45,
          tip: 'Before cleaning the cooler fins, spin the fan by hand and listen for bearing noise.',
          language: 'hi',
          status: 'pending_approval',
          author: 'Ravi',
          simulated: true,
        },
      },
    },
    {
      k: 'agent',
      text: 'Fix note save हो गया। Supervisor की approval के बाद यह अगली shift को भी दिखेगा।',
      lang: 'hi',
      ttfa: 560,
      mark: 'saved',
    },
  ],
}

const bargetest: Scenario = {
  id: 'bargetest',
  label: 'Barge-in test',
  lang: 'en',
  steps: [
    {
      k: 'agent',
      text: 'This is a long simulated answer so you can test interrupting. Start talking at any point and the sound should stop at once. The first-audio and server figures in this session are scripted, but the local barge-in figure is timed on this device when the microphone is on. I will keep going for a while so there is plenty of time to try it more than once. Say anything you like. A short cough or a bang should only pause me for a moment, and then I carry on from where I stopped. Real speech should stop me completely. That is the end of the test answer.',
      lang: 'en',
      ttfa: 500,
      mark: 'bargetest',
    },
  ],
}

export const SCENARIOS: Record<ScenarioId, Scenario> = { e47, tamil, marathi, debrief, bargetest }
export const SCENARIO_ORDER: ScenarioId[] = ['e47', 'tamil', 'marathi', 'debrief', 'bargetest']
