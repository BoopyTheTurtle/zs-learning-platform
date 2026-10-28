import { Link, NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { resetDemo } from "./api";
import CommanderPage from "./desk/CommanderPage";
import InstructorPage from "./desk/InstructorPage";
import PilotPage from "./desk/PilotPage";
import MobileShell from "./mobile/MobileShell";
import { Icon } from "./ui";
import "./demo.css";

/**
 * The clickable TCCC/CLS prototype under /demo. It runs on simulated services (api.ts) and
 * needs no sign-in, so it works with the backend down. Real screens replace it page by page.
 */
export default function DemoApp() {
  return (
    <div className="zs" lang="lv">
      <DemoStrip />
      <Routes>
        <Route index element={<Landing />} />
        <Route path="m/*" element={<MobileShell />} />
        <Route path="instruktors" element={<InstructorPage />} />
        <Route path="komandieris" element={<CommanderPage />} />
        <Route path="pilots" element={<PilotPage />} />
        <Route path="*" element={<Navigate to="/demo" replace />} />
      </Routes>
    </div>
  );
}

function DemoStrip() {
  return (
    <div className="demo-strip" role="note">
      <strong style={{ whiteSpace: "nowrap" }}>PROTOTIPS</strong>
      <span className="faint" style={{ whiteSpace: "nowrap" }} title="Dati, AI un drošība šajā prototipā ir simulēti">
        · simulēts
      </span>
      <nav aria-label="Demonstrācijas lomas">
        <NavLink to="/demo" end>
          Sākums
        </NavLink>
        <NavLink to="/demo/m">Zemessargs</NavLink>
        <NavLink to="/demo/instruktors">Instruktors</NavLink>
        <NavLink to="/demo/komandieris">Komandieris</NavLink>
        <NavLink to="/demo/pilots">Pilota rādītāji</NavLink>
      </nav>
    </div>
  );
}

function Landing() {
  const navigate = useNavigate();
  const start = (withProfile: boolean) => {
    resetDemo(withProfile);
    navigate(withProfile ? "/demo/m" : "/demo/m/sakt");
  };
  return (
    <main className="landing stack-lg">
      <div className="stack">
        <span className="eyebrow">Zemessardze · TCCC / CLS atkārtošana</span>
        <h1 style={{ fontSize: "2.1rem", maxWidth: 720 }}>Īsi, reālistiski treniņi, kas uztur pirmās palīdzības zināšanas starp kursiem</h1>
        <p className="muted" style={{ maxWidth: 680 }}>
          Klikšķināms prototips. Saturs balstās uz oficiālajiem LV TCCC moduļiem 1–8 ar precīzām slaidu atsaucēm. Atbildes un
          skaidrojumi ir melnraksti, līdz tos apstiprina instruktors. AI, drošība un sinhronizācija šeit ir simulēti.
        </p>
      </div>

      <div className="grid-2">
        <section className="card stack">
          <h2>3 minūšu demonstrācija</h2>
          <ol className="demo-path">
            <li>Zemessargs atver lietotni</li>
            <li>Sāk 5 minūšu atkārtošanas scenāriju</li>
            <li>Pieņem lēmumu un saņem atgriezenisko saiti ar avotu</li>
            <li>Redz personalizētas tēmas atkārtošanai</li>
            <li>Instruktors pārskata un apstiprina AI melnrakstu</li>
            <li>Komandiera gatavības pārskats un pilota rādītāji</li>
          </ol>
          <button type="button" className="btn btn-primary btn-block" onClick={() => start(true)}>
            Sākt demonstrāciju <Icon name="arrow" size={18} />
          </button>
          <button type="button" className="btn btn-secondary btn-block" onClick={() => start(false)}>
            Sākt ar reģistrāciju un sākuma testu
          </button>
        </section>

        <section className="card stack">
          <h2>Principi, kas šeit ir redzami</h2>
          <ul className="stack small" style={{ margin: 0, paddingLeft: "1.1rem" }}>
            <li>AI tikai stāsta un citē; lēmumus un atbildes nosaka apstiprināts saturs.</li>
            <li>AI rezultāts ir melnraksts. Publicē tikai cilvēks, un katra darbība nonāk audita žurnālā.</li>
            <li>Valoda: lokāli izvietots latviešu valodas modelis vai līdzvērtīgs; slēgtā režīmā nekas neiziet ārpus tīkla.</li>
            <li>Kursanti ir pseidonīmi; komandieris redz vienības gatavību, nevis rezultātus vai medicīnisku informāciju.</li>
            <li>5. modulis nav saņemts un ir atzīmēts kā nepieejams.</li>
          </ul>
        </section>
      </div>

      <div className="role-grid">
        <RoleCard to="/demo/m" icon="shield" title="Zemessargs" text="Mobilā lietotne: treniņš, atgriezeniskā saite, AI instruktors, progress." />
        <RoleCard to="/demo/instruktors" icon="inbox" title="Instruktors" text="Melnrakstu pārskatīšana, saturs, versijas un audita žurnāls." />
        <RoleCard to="/demo/komandieris" icon="users" title="Komandieris" text="Vienības gatavība, atkārtošanas vajadzība, kavētie uzdevumi." />
        <RoleCard to="/demo/pilots" icon="chart" title="Pilota rādītāji" text="Efektivitātes mērījumi: dalība, atgriešanās, zināšanu noturība." />
      </div>
    </main>
  );
}

function RoleCard({ to, icon, title, text }: { to: string; icon: Parameters<typeof Icon>[0]["name"]; title: string; text: string }) {
  return (
    <Link to={to} className="card card-link stack">
      <span style={{ color: "var(--sand)" }}>
        <Icon name={icon} size={26} />
      </span>
      <h3>{title}</h3>
      <p className="small muted">{text}</p>
    </Link>
  );
}
