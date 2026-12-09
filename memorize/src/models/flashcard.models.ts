export interface UserStatus {
  username: string;
  total: number;
  aprendidas: number;
  turno: number;
  todas_aprendidas: boolean;
}

export interface FlashcardItem {
  en: string;
  verdes: number;
  amarelos: number;
}

export interface ProximoResponse {
  status: UserStatus;
  card: FlashcardItem | null;
}

export interface ResponderResponse {
  acertou: boolean;
  exato: boolean;
  alvo: string;
  traducoes: string[];
  verdes: number;
  amarelos: number;
  status: UserStatus;
}

export interface ImportarResponse {
  adicionadas: number;
  ignoradas: number;
  status: UserStatus;
}