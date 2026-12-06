import type { Lang } from './protocol'

// The few labels a technician reads on the Live screen, in their own language.
// Everything else (glass box, dashboard, trial) is supervisor-facing and English.

type Key =
  | 'ready'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'interrupted'
  | 'tapToStart'
  | 'tapToInterrupt'
  | 'confirm'
  | 'cancel'
  | 'done'
  | 'lotoRequired'
  | 'lotoLocked'
  | 'lotoConfirmed'
  | 'sayYes'

type UiLang = 'en' | 'hi' | 'ta' | 'mr'

const STRINGS: Record<UiLang, Record<Key, string>> = {
  en: {
    ready: 'Ready',
    listening: 'Listening',
    thinking: 'Thinking',
    speaking: 'Speaking',
    interrupted: 'Stopped',
    tapToStart: 'Tap to start',
    tapToInterrupt: 'Tap to interrupt',
    confirm: 'Confirm',
    cancel: 'Cancel',
    done: 'Done',
    lotoRequired: 'LOTO not confirmed',
    lotoLocked: 'Hazardous steps stay locked until you confirm lockout-tagout.',
    lotoConfirmed: 'LOTO confirmed',
    sayYes: 'Say “yes” or tap Confirm',
  },
  hi: {
    ready: 'तैयार',
    listening: 'सुन रहा हूँ',
    thinking: 'सोच रहा हूँ',
    speaking: 'बोल रहा हूँ',
    interrupted: 'रुक गया',
    tapToStart: 'शुरू करने के लिए दबाएँ',
    tapToInterrupt: 'रोकने के लिए दबाएँ',
    confirm: 'पक्का करें',
    cancel: 'रद्द करें',
    done: 'हो गया',
    lotoRequired: 'LOTO की पुष्टि नहीं हुई',
    lotoLocked: 'जब तक lockout-tagout पक्का नहीं होता, खतरे वाले steps बंद रहेंगे।',
    lotoConfirmed: 'LOTO की पुष्टि हो गई',
    sayYes: '“हाँ” बोलें या Confirm दबाएँ',
  },
  mr: {
    ready: 'तयार',
    listening: 'ऐकतोय',
    thinking: 'विचार करतोय',
    speaking: 'बोलतोय',
    interrupted: 'थांबलो',
    tapToStart: 'सुरू करण्यासाठी दाबा',
    tapToInterrupt: 'थांबवण्यासाठी दाबा',
    confirm: 'पक्कं करा',
    cancel: 'रद्द करा',
    done: 'झालं',
    lotoRequired: 'LOTO ची खात्री झालेली नाही',
    lotoLocked: 'Lockout-tagout पक्कं होईपर्यंत धोक्याच्या steps बंद राहतील.',
    lotoConfirmed: 'LOTO ची खात्री झाली',
    sayYes: '“हो” म्हणा किंवा Confirm दाबा',
  },
  ta: {
    ready: 'தயார்',
    listening: 'கேட்கிறேன்',
    thinking: 'யோசிக்கிறேன்',
    speaking: 'பேசுகிறேன்',
    interrupted: 'நிறுத்தினேன்',
    tapToStart: 'தொடங்க தட்டவும்',
    tapToInterrupt: 'நிறுத்த தட்டவும்',
    confirm: 'உறுதி செய்',
    cancel: 'ரத்து செய்',
    done: 'முடிந்தது',
    lotoRequired: 'LOTO உறுதி செய்யப்படவில்லை',
    lotoLocked: 'Lockout-tagout உறுதியாகும் வரை ஆபத்தான steps பூட்டப்பட்டிருக்கும்.',
    lotoConfirmed: 'LOTO உறுதி செய்யப்பட்டது',
    sayYes: '“ஆமா” சொல்லுங்கள் அல்லது Confirm தட்டவும்',
  },
}

function uiLang(lang: Lang | 'auto' | undefined): UiLang {
  if (lang === 'hi' || lang === 'hinglish') return 'hi'
  if (lang === 'ta' || lang === 'mr') return lang
  return 'en'
}

export function t(key: Key, lang: Lang | 'auto' | undefined): string {
  return STRINGS[uiLang(lang)][key]
}
