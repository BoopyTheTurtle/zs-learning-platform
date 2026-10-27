import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";

/** A core picture. An <img> cannot send the bearer token, so fetch it and show a blob URL. */
export default function AuthImage({ path, alt, className }: { path: string; alt: string; className?: string }) {
  const { getBlob } = useAuth();
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    let url: string | null = null;
    setSrc(null);
    setFailed(false);
    getBlob(path)
      .then((blob) => {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [getBlob, path]);

  if (failed) return <span role="img" aria-label={alt} className="quiz-image-missing" />;
  if (!src) return <span className="quiz-image-missing" aria-hidden="true" />;
  return <img src={src} alt={alt} className={className} />;
}
