interface Props {
  value: number | null;
  max: number;
  label?: string;
}

export function MajorEtfBar({ value, max, label }: Props) {
  return (
    <div className="major-etf-bar" aria-label={label}>
      {value !== null && value !== 0 && <i className={value > 0 ? "positive" : "negative"}
        style={{ width: Math.abs(value) / max * 50 + "%" }} />}
    </div>
  );
}
