export default function ResultExplanation({ text }) {
  if (typeof text !== "string" || !text.trim()) return null;

  return <p className="result-explanation">{text}</p>;
}
