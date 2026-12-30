export interface Option<Id extends string = string> { id: Id; label: string }

interface Props<Id extends string> { label: string; options: readonly Option<Id>[]; value: Id; onChange: (id: Id) => void }

/** A small group of buttons where exactly one is pressed. */
export function Segments<Id extends string>({ label, options, value, onChange }: Props<Id>) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {options.map(option => (
        <button key={option.id} type="button" aria-pressed={option.id === value} onClick={() => onChange(option.id)}>{option.label}</button>
      ))}
    </div>
  );
}
