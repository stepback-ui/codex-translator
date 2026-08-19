export type Language = "en" | "zh";
export type SourceLanguage = "auto" | Language;

export interface TranslateRequest {
  text: string;
  source: SourceLanguage;
  target: Language;
}

export interface TranslateResult {
  translatedText: string;
  detectedSource: Language;
  source: SourceLanguage;
  target: Language;
  provider: string;
  dictionaryTerm: string | null;
}

export interface Meaning {
  partOfSpeech: string;
  definitionEn: string;
  definitionZh: string;
}

export interface WordForm {
  label: string;
  value: string;
}

export interface WordRoot {
  morpheme: string;
  rootType: string;
  meaning: string;
  origin: string | null;
}

export interface RelationGroup {
  sense: string;
  partOfSpeech: string;
  synonyms: string[];
  antonyms: string[];
  derived: string[];
}

export interface Example {
  en: string;
  zh: string;
  sourceId: string;
}

export interface Frequency {
  bnc: number | null;
  contemporary: number | null;
  collins: number | null;
  oxford3000: boolean;
  examTags: string[];
}

export interface DataSource {
  id: string;
  name: string;
  url: string;
  license: string;
}

export interface WordDetail {
  word: string;
  lemma: string;
  phonetic: string | null;
  meanings: Meaning[];
  forms: WordForm[];
  roots: WordRoot[];
  relations: RelationGroup[];
  examples: Example[];
  frequency: Frequency;
  etymology: string | null;
  sources: DataSource[];
}

export interface Suggestion {
  term: string;
  translation: string | null;
}

export interface HealthResult {
  status: "ok" | "degraded";
  dictionaryReady: boolean;
  translationConfigured: boolean;
  translationReady: boolean;
  provider: string;
}

export interface RuntimeActivity {
  activeClients: number;
  everConnected: boolean;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}
