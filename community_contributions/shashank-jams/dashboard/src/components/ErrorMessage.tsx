export function ErrorMessage({ message }: Readonly<{ message: string }>) {
  return (
    <p role="alert" className="alert">
      {message}
    </p>
  );
}
