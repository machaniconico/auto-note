//! フロントから開いてよいプロジェクト内のパスの判定。
//!
//! opener プラグインの path スコープは静的な glob でしか書けず、別プロジェクトの記事や履歴配下の任意の
//! ファイルまで許してしまう。そこで path を開く権限はプラグインから外し、起動時のプロジェクトフォルダ
//! (サイドカーと同じ値)に対する相対パスだけを受け取り、実体パスで次の場所に限る。
//!   - `articles/` 直下の `.md` ファイル
//!   - `.auto-note/history/` 配下のフォルダと `.md` ファイル
//!   - `.auto-note/dashboard.html`
//!   - `.auto-note/reports/` 直下の `.csv` ファイル
//!   - `.auto-note/publish-ready/` と `.auto-note/helpers/` 直下の `.html` ファイル

use std::io;
use std::path::{self, Component, Path, PathBuf};

use crate::error::{ErrorKind, RpcErrorData};

fn rejected(message: &str) -> RpcErrorData {
    RpcErrorData::new(ErrorKind::Validation, message, false)
}

fn is_md(path: &Path) -> bool {
    path.extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("md"))
}

/// opener の比較に使うプロジェクトのパス。
pub struct ProjectDir {
    path: PathBuf,
    canonical: bool,
}

impl ProjectDir {
    pub fn at_startup(configured: &Path) -> io::Result<Self> {
        match dunce::canonicalize(configured) {
            Ok(path) => Ok(Self {
                path,
                canonical: true,
            }),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Self {
                path: path::absolute(configured)?,
                canonical: false,
            }),
            Err(error) => Err(error),
        }
    }

    #[cfg(test)]
    fn as_path(&self) -> &Path {
        &self.path
    }

    pub fn resolve(&self, rel: &str) -> Result<PathBuf, RpcErrorData> {
        resolve_path(&self.path, self.canonical, rel)
    }
}

/// 起動時に確定したプロジェクトを基準に、開いてよい実体パスを返す。
pub fn resolve_project_path(project: &Path, rel: &str) -> Result<PathBuf, RpcErrorData> {
    resolve_path(project, true, rel)
}

fn resolve_path(project: &Path, canonical: bool, rel: &str) -> Result<PathBuf, RpcErrorData> {
    let rel_path = Path::new(rel);
    if rel.is_empty() || rel.starts_with(['/', '\\']) || rel_path.is_absolute() {
        return Err(rejected(
            "プロジェクトフォルダからの相対パスを指定してください",
        ));
    }
    if !rel_path
        .components()
        .all(|component| matches!(component, Component::Normal(_)))
    {
        return Err(rejected("パスに使えない要素が含まれています"));
    }

    let not_found = |_| RpcErrorData::new(ErrorKind::NotFound, "ファイルが見つかりません", false);
    let resolved_project;
    let project = if canonical {
        project
    } else {
        resolved_project = dunce::canonicalize(project).map_err(not_found)?;
        &resolved_project
    };
    let target = project.join(rel_path).canonicalize().map_err(not_found)?;

    // On Windows canonicalize and dunce can use different prefixes for the same path.
    let project_path = dunce::simplified(project);
    let Some(project) = target
        .ancestors()
        .find(|ancestor| dunce::simplified(ancestor) == project_path)
    else {
        return Err(rejected("このアプリからは開けない場所です"));
    };
    let articles = project.join("articles");
    let history = project.join(".auto-note").join("history");
    let allowed =
        if rel_path.starts_with(".auto-note") && !rel_path.starts_with(".auto-note/history") {
            let dashboard = Path::new(".auto-note/dashboard.html");
            // dir 直下の ext ファイルだけ。相対パスと実体パスの両方で確かめる(リンクで外へ出る物を除く)。
            let direct = |dir: &str, ext: &str| {
                let dir = Path::new(dir);
                rel_path.parent() == Some(dir)
                    && rel_path.extension().is_some_and(|e| e == ext)
                    && target.parent() == Some(project.join(dir).as_path())
                    && target.extension().is_some_and(|e| e == ext)
            };
            target.is_file()
                && ((rel_path == dashboard && target == project.join(dashboard))
                    || direct(".auto-note/reports", "csv")
                    || direct(".auto-note/publish-ready", "html")
                    || direct(".auto-note/helpers", "html"))
        } else if target.parent() == Some(articles.as_path()) {
            target.is_file() && is_md(&target)
        } else if target.starts_with(&history) {
            target.is_dir() || (target.is_file() && is_md(&target))
        } else {
            false
        };
    if allowed {
        Ok(target)
    } else {
        Err(rejected("このアプリからは開けない場所です"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn project() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        fs::create_dir_all(dir.path().join("articles")).unwrap();
        fs::create_dir_all(dir.path().join(".auto-note/history/a")).unwrap();
        fs::write(dir.path().join("articles/a.md"), "x").unwrap();
        fs::write(dir.path().join("articles/run.sh"), "x").unwrap();
        fs::write(dir.path().join(".auto-note/history/a/r.md"), "x").unwrap();
        fs::write(dir.path().join(".auto-note/history/a/r.exe"), "x").unwrap();
        fs::write(dir.path().join("secret.md"), "x").unwrap();
        dir
    }

    fn kind(project: &Path, rel: &str) -> Option<ErrorKind> {
        resolve_project_path(&project.canonicalize().unwrap(), rel)
            .err()
            .map(|error| error.kind)
    }

    #[cfg(windows)]
    #[test]
    fn review3_f2_startup_project_uses_a_regular_windows_path() {
        let dir = project();
        let project = ProjectDir::at_startup(dir.path()).unwrap();

        assert!(!project.as_path().to_string_lossy().starts_with(r"\\?\"));
        assert_eq!(
            project.resolve("articles/a.md").unwrap(),
            dir.path().join("articles/a.md").canonicalize().unwrap()
        );
        assert!(project.resolve(".auto-note/history/a").is_ok());
    }

    #[cfg(not(windows))]
    #[test]
    fn review3_f2_startup_project_returns_the_canonical_path() {
        let dir = project();
        let configured = dir.path().join("articles/..");
        let project = ProjectDir::at_startup(&configured).unwrap();

        assert_eq!(project.as_path(), dir.path().canonicalize().unwrap());
    }

    #[test]
    fn review3_startup_project_accepts_a_missing_folder() {
        let parent = tempfile::tempdir().unwrap();
        let configured = parent.path().join("missing-project");
        let project = ProjectDir::at_startup(&configured).unwrap();

        assert_eq!(
            project.as_path(),
            std::env::current_dir().unwrap().join(&configured)
        );
        assert!(!project.as_path().exists());
    }

    #[test]
    fn review4_m1_allows_opening_a_file_in_a_project_created_after_startup() {
        let parent = tempfile::tempdir().unwrap();
        fs::create_dir(parent.path().join("existing")).unwrap();
        let configured = parent.path().join("existing/../new-project");
        let project = ProjectDir::at_startup(&configured).unwrap();
        assert_eq!(
            project.resolve("articles/a.md").unwrap_err().kind,
            ErrorKind::NotFound
        );

        let article = parent.path().join("new-project/articles/a.md");
        fs::create_dir_all(article.parent().unwrap()).unwrap();
        fs::write(&article, "x").unwrap();
        assert_eq!(
            project.resolve("articles/a.md").unwrap(),
            article.canonicalize().unwrap()
        );
    }

    #[test]
    fn review_f11_allows_articles_and_history_only() {
        let dir = project();
        let root = dir.path().canonicalize().unwrap();
        assert_eq!(
            resolve_project_path(&root, "articles/a.md").unwrap(),
            root.join("articles/a.md")
        );
        assert!(resolve_project_path(&root, ".auto-note/history/a").is_ok());
        assert!(resolve_project_path(&root, ".auto-note/history/a/r.md").is_ok());
        for rel in [
            "articles/run.sh",
            ".auto-note/history/a/r.exe",
            "secret.md",
            "articles",
            ".auto-note",
        ] {
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
    }

    #[test]
    fn allows_dashboard_html() {
        let dir = project();
        let root = dir.path().canonicalize().unwrap();
        let rel = ".auto-note/dashboard.html";
        fs::write(root.join(rel), "<html></html>").unwrap();
        assert_eq!(resolve_project_path(&root, rel).unwrap(), root.join(rel));
    }

    #[test]
    fn allows_report_csv() {
        let dir = project();
        let root = dir.path().canonicalize().unwrap();
        fs::create_dir(root.join(".auto-note/reports")).unwrap();
        let rel = ".auto-note/reports/x.csv";
        fs::write(root.join(rel), "file,title").unwrap();
        assert_eq!(resolve_project_path(&root, rel).unwrap(), root.join(rel));
    }

    #[test]
    fn rejects_other_auto_note_files() {
        let dir = project();
        fs::create_dir_all(dir.path().join(".auto-note/reports/sub")).unwrap();
        for rel in [
            ".auto-note/reports/x.txt",
            ".auto-note/reports/sub/x.csv",
            ".auto-note/settings.json",
            ".auto-note/reports.csv",
            ".auto-note/other.html",
        ] {
            fs::write(dir.path().join(rel), "x").unwrap();
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
        let directory = ".auto-note/reports/directory.csv";
        fs::create_dir(dir.path().join(directory)).unwrap();
        assert_eq!(kind(dir.path(), directory), Some(ErrorKind::Validation));
    }

    #[test]
    fn rejects_report_and_dashboard_case_variants_and_extra_extensions() {
        let dir = project();
        fs::create_dir(dir.path().join(".auto-note/reports")).unwrap();
        for rel in [
            ".auto-note/DASHBOARD.HTML",
            ".auto-note/reports/x.CSV",
            ".auto-note/dashboard.html.lnk",
            ".auto-note/reports/x.csv.exe",
        ] {
            fs::write(dir.path().join(rel), "x").unwrap();
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rejects_reports_directory_symlink_escape() {
        let dir = project();
        let other = tempfile::tempdir().unwrap();
        fs::write(other.path().join("x.csv"), "file,title").unwrap();
        std::os::unix::fs::symlink(other.path(), dir.path().join(".auto-note/reports")).unwrap();
        assert_eq!(
            kind(dir.path(), ".auto-note/reports/x.csv"),
            Some(ErrorKind::Validation)
        );
    }

    #[test]
    fn allows_publish_ready_html() {
        let dir = project();
        let root = dir.path().canonicalize().unwrap();
        fs::create_dir(root.join(".auto-note/publish-ready")).unwrap();
        let rel = ".auto-note/publish-ready/a.html";
        fs::write(root.join(rel), "<html></html>").unwrap();
        assert_eq!(resolve_project_path(&root, rel).unwrap(), root.join(rel));
    }

    #[test]
    fn allows_helpers_html() {
        let dir = project();
        let root = dir.path().canonicalize().unwrap();
        fs::create_dir(root.join(".auto-note/helpers")).unwrap();
        let rel = ".auto-note/helpers/note.html";
        fs::write(root.join(rel), "<html></html>").unwrap();
        assert_eq!(resolve_project_path(&root, rel).unwrap(), root.join(rel));
    }

    #[test]
    fn rejects_nested_or_non_html_in_helper_dirs() {
        let dir = project();
        for helper_dir in [".auto-note/publish-ready", ".auto-note/helpers"] {
            fs::create_dir_all(dir.path().join(helper_dir).join("sub")).unwrap();
            for name in ["sub/x.html", "x.txt", "x.HTML", "x.html.exe", "x.js"] {
                let rel = format!("{helper_dir}/{name}");
                fs::write(dir.path().join(&rel), "x").unwrap();
                assert_eq!(kind(dir.path(), &rel), Some(ErrorKind::Validation), "{rel}");
            }
            let directory = format!("{helper_dir}/directory.html");
            fs::create_dir(dir.path().join(&directory)).unwrap();
            assert_eq!(kind(dir.path(), &directory), Some(ErrorKind::Validation));
        }
        // 他のフォルダの html、フォルダ自体
        fs::write(dir.path().join(".auto-note/other.html"), "x").unwrap();
        for rel in [".auto-note/other.html", ".auto-note/helpers"] {
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rejects_helper_dirs_symlink_escape() {
        let dir = project();
        let other = tempfile::tempdir().unwrap();
        fs::write(other.path().join("x.html"), "<html></html>").unwrap();
        for helper_dir in [".auto-note/publish-ready", ".auto-note/helpers"] {
            std::os::unix::fs::symlink(other.path(), dir.path().join(helper_dir)).unwrap();
            assert_eq!(
                kind(dir.path(), &format!("{helper_dir}/x.html")),
                Some(ErrorKind::Validation)
            );
        }
        // ディレクトリ内のファイルのリンク
        fs::remove_file(dir.path().join(".auto-note/helpers")).unwrap();
        fs::create_dir(dir.path().join(".auto-note/helpers")).unwrap();
        std::os::unix::fs::symlink(
            other.path().join("x.html"),
            dir.path().join(".auto-note/helpers/link.html"),
        )
        .unwrap();
        assert_eq!(
            kind(dir.path(), ".auto-note/helpers/link.html"),
            Some(ErrorKind::Validation)
        );
    }

    #[cfg(unix)]
    #[test]
    fn rejects_dashboard_symlink_to_article() {
        let dir = project();
        let rel = ".auto-note/dashboard.html";
        std::os::unix::fs::symlink(dir.path().join("articles/a.md"), dir.path().join(rel)).unwrap();
        assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation));
    }

    #[cfg(unix)]
    #[test]
    fn rejects_dashboard_symlink_escape() {
        let dir = project();
        let other = project();
        let rel = ".auto-note/dashboard.html";
        fs::write(other.path().join(rel), "<html></html>").unwrap();
        std::os::unix::fs::symlink(other.path().join(rel), dir.path().join(rel)).unwrap();
        assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation));
    }

    #[test]
    fn review_f11_rejects_traversal_and_absolute_paths() {
        let dir = project();
        let outside = dir.path().join("secret.md");
        for rel in [
            "articles/../secret.md",
            "../secret.md",
            "./articles/a.md",
            "",
            "/etc/passwd",
            "\\articles\\a.md",
            outside.to_str().unwrap(),
            dir.path().join("articles/a.md").to_str().unwrap(),
        ] {
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
    }

    #[test]
    fn review_f11_rejects_paths_outside_the_project() {
        let dir = project();
        let other = project();
        fs::create_dir_all(dir.path().join("sub")).unwrap();
        // 別プロジェクトの記事・存在しないファイルは開けない
        let rel = format!(
            "sub/../../{}/articles/a.md",
            other.path().file_name().unwrap().to_str().unwrap()
        );
        assert_eq!(kind(dir.path(), &rel), Some(ErrorKind::Validation));
        assert_eq!(
            kind(dir.path(), "articles/missing.md"),
            Some(ErrorKind::NotFound)
        );
    }

    #[cfg(unix)]
    #[test]
    fn review2_f9_startup_project_survives_configured_symlink_retargeting() {
        let first = project();
        let second = project();
        let config = tempfile::tempdir().unwrap();
        let link = config.path().join("project");
        std::os::unix::fs::symlink(first.path(), &link).unwrap();
        let project = ProjectDir::at_startup(&link).unwrap();
        fs::remove_file(&link).unwrap();
        std::os::unix::fs::symlink(second.path(), &link).unwrap();

        let expected = first.path().canonicalize().unwrap();
        assert_eq!(project.as_path(), expected);
        assert_eq!(
            project.resolve("articles/a.md").unwrap(),
            expected.join("articles/a.md"),
            "review2-f9: the opener must use the sidecar's startup project"
        );
    }

    #[cfg(unix)]
    #[test]
    fn review_f11_rejects_symlinks_leaving_the_allowed_folders() {
        let dir = project();
        let other = project();
        std::os::unix::fs::symlink(
            other.path().join("articles/a.md"),
            dir.path().join("articles/link.md"),
        )
        .unwrap();
        std::os::unix::fs::symlink(
            dir.path().join("secret.md"),
            dir.path().join("articles/secret.md"),
        )
        .unwrap();
        std::os::unix::fs::symlink(
            other.path().join(".auto-note"),
            dir.path().join(".auto-note/history/b"),
        )
        .unwrap();
        std::os::unix::fs::symlink(
            other.path().join("articles"),
            dir.path().join("articles/dir.md"),
        )
        .unwrap();
        for rel in [
            "articles/link.md",
            "articles/secret.md",
            ".auto-note/history/b",
            ".auto-note/history/b/history/a/r.md",
            "articles/dir.md/a.md",
        ] {
            assert_eq!(kind(dir.path(), rel), Some(ErrorKind::Validation), "{rel}");
        }
    }
}
