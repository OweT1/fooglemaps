export default function CenteredMessage({ text, children }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      <p className="text-sm text-content-muted">{text}</p>
      {children ? <div className="mt-4">{children}</div> : null}
    </div>
  );
}