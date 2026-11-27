import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { defaultLanguage, isLanguage, languageNames, languages, preferenceKey, translate, type Language, type MessageKey } from './messages';

function initialLanguage(): Language {
  try {
    const saved = localStorage.getItem(preferenceKey);
    return isLanguage(saved) ? saved : defaultLanguage;
  } catch {
    return defaultLanguage;
  }
}

function localeTools(language: Language) {
  const standard = new Intl.NumberFormat(language);
  const currency = new Intl.NumberFormat(language, {style: 'currency', currency: 'USD', currencyDisplay: 'code'});
  const compact = new Intl.NumberFormat(language, {style: 'currency', currency: 'USD', currencyDisplay: 'narrowSymbol', notation: 'compact', maximumFractionDigits: 1});
  const ratio = new Intl.NumberFormat(language, {style: 'percent', maximumFractionDigits: 1});
  const dates = new Intl.DateTimeFormat(language, {dateStyle: 'medium', timeZone: 'UTC'});
  const shortDates = new Intl.DateTimeFormat(language, {month: 'short', day: 'numeric', timeZone: 'UTC'});
  return {
    t: (key: MessageKey, params?: Record<string, string>) => translate(language, key, params),
    number: (value: number) => standard.format(value),
    money: (value: number) => currency.format(value),
    compactMoney: (value: number) => compact.format(value),
    percent: (value: number) => ratio.format(value),
    date: (iso: string) => dates.format(new Date(iso)),
    shortDate: (iso: string) => shortDates.format(new Date(iso)),
    dateRange: (start: string, end: string) => dates.formatRange(new Date(start), new Date(end)),
  };
}

type LocaleContext = ReturnType<typeof localeTools> & {language: Language; setLanguage: (language: Language) => void};
const Locale = createContext<LocaleContext | undefined>(undefined);

export function LocaleProvider({children}: {children: ReactNode}) {
  const [language, setLanguage] = useState(initialLanguage);
  const value = useMemo(() => ({language, setLanguage, ...localeTools(language)}), [language]);
  useEffect(() => {
    document.documentElement.lang = language;
    try { localStorage.setItem(preferenceKey, language); } catch { /* storage may be disabled */ }
  }, [language]);
  return <Locale.Provider value={value}>{children}</Locale.Provider>;
}

export function useLocale() {
  const value = useContext(Locale);
  if (!value) throw new Error('LocaleProvider is required');
  return value;
}

export function LanguageSelector() {
  const {language, setLanguage, t} = useLocale();
  return <label className="language-control">{t('language')}
    <select value={language} onChange={event => {
      if (isLanguage(event.target.value)) setLanguage(event.target.value);
    }}>
      {languages.map(code => <option key={code} value={code} lang={code}>{languageNames[code]}</option>)}
    </select>
  </label>;
}
