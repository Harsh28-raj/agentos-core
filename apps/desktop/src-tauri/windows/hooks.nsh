; NSIS installer hooks (SPEC-P7.2b), wired in tauri.conf.json -> bundle.windows.nsis.installerHooks.
;
; Uninstall with "Delete the application data" ticked (Tauri's own checkbox, or /DELETEAPPDATA when silent) also runs
; `orbaveld wipe --yes`: ~\.orbavel, the WebView folders, every keychain entry the app wrote and the code sandbox
; profile. Runs before the files are deleted, so the installed sidecar still exists. Never during an update.

!macro NSIS_HOOK_PREUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    ; wipe refuses while the app holds a file in ~\.orbavel open: close it first (the template's own check).
    !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
    ${If} ${FileExists} "$INSTDIR\orbaveld\orbaveld.exe"
      DetailPrint "Deleting ${PRODUCTNAME} data (orbaveld wipe)..."
      nsExec::ExecToLog '"$INSTDIR\orbaveld\orbaveld.exe" wipe --yes'
      Pop $0
      ${If} $0 != 0
        DetailPrint "Some ${PRODUCTNAME} data could not be deleted (exit $0). Run 'orbavel wipe' later to finish."
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend
