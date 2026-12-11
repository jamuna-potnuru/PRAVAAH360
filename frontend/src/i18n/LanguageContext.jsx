import { createContext, useContext, useEffect, useState } from "react";
import { TRANSLATIONS } from "./translations";

const LanguageContext = createContext({
  lang: "en",
  setLang: () => {},
  t: (key) => key,
});

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    const saved = localStorage.getItem("pravaah_lang");
    return saved && TRANSLATIONS[saved] ? saved : "en";
  });

  useEffect(() => {
    localStorage.setItem("pravaah_lang", lang);
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = (next) => {
    if (TRANSLATIONS[next]) setLangState(next);
  };

  const t = (key) => TRANSLATIONS[lang]?.[key] ?? TRANSLATIONS.en[key] ?? key;

  return <LanguageContext.Provider value={{ lang, setLang, t }}>{children}</LanguageContext.Provider>;
}

export function useLanguage() {
  return useContext(LanguageContext);
}
