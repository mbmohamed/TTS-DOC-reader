// Web speech. In Expo, replace with expo-speech.
export function speak(text: string, rate: number, onDone: () => void): (() => void) | null {
  const voice = window.speechSynthesis?.getVoices().find(v => v.localService && v.lang.startsWith('en'));
  if (!voice) return null;
  const u = new SpeechSynthesisUtterance(text); u.voice = voice; u.rate = rate; u.onend = onDone; speechSynthesis.speak(u);
  return () => { u.onend = null; speechSynthesis.cancel(); };
}
