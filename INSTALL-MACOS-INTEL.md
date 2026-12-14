# AI Agent on an Intel Mac (Blender 4.5 LTS)

Your Mac is a 16-inch MacBook Pro (2019, Intel). Blender 5.x is not built for
Intel Macs, so use **Blender 4.5 LTS**. The same add-on zip works on 4.5 LTS and
on 5.x, so nothing changes if you later move to an Apple Silicon Mac.

## 1. Get Blender 4.5 LTS

1. Open <https://www.blender.org/download/lts/>.
2. Pick the **Blender 4.5 LTS** release.
3. Download the **macOS Intel** file: `blender-4.5.9-macos-x64.dmg`.
   Do not take the Apple Silicon file; your Mac is Intel.
4. Open the .dmg and drag Blender into Applications.
5. First launch: if macOS says it cannot verify the app, right-click Blender in
   Applications, choose Open, then Open again.

## 2. Install the add-on

1. Open Blender.
2. Menu **Blender > Preferences** (or `Cmd+,`).
3. Left column: **Add-ons**.
4. Top-right of that panel: the **arrow** button, then **Install from Disk...**.
5. Choose `blender_ai_agent-1.0.3.zip`.
6. Find **AI Agent** in the list and tick the box next to it.
   It appears under the **3D View** category.

On Blender 4.5 you can also drop the zip on the window; both routes end in the
same list.

## 3. First run

1. In the 3D viewport press **N** to open the sidebar.
2. Click the **AI Agent** tab on the right edge.
3. Paste a Google AI Studio key from <https://aistudio.google.com/apikey>.
4. Press **Test key**. You should see the model it picked, and the certificate
   store it found, in the Setup block.
5. Type a request, for example "make a wooden chair", and press **Send**.
   Add a photo with **+ Photo** if you want it to build from a picture.

The key is stored in Blender's preferences, never inside a .blend file.

## Notes

- Blender 4.5 LTS is supported until mid-2027; 4.5.9 is the current LTS patch.
- If the panel says a request failed, the message now names the cause (no
  internet, DNS, TLS, timeout, or an HTTP error from the server).
- Uninstalling Blender removes its app data, so export any .blend project you
  care about before removing it.

---

# Hinglish (Roman Hindi)

Aapka Mac 16-inch MacBook Pro 2019 hai, yaani Intel. Blender 5.x Intel Mac ke
liye banaya hi nahi gaya, isliye **Blender 4.5 LTS** use karna hai. Yahi add-on
zip 4.5 LTS aur 5.x dono par chalta hai, to baad me Apple Silicon Mac aaye to
kuch badalna nahi padega.

## 1. Blender 4.5 LTS download karo

1. <https://www.blender.org/download/lts/> kholo.
2. **Blender 4.5 LTS** wala release chuno.
3. **macOS Intel** file lo: `blender-4.5.9-macos-x64.dmg`.
   Apple Silicon wali file mat lena, aapka Mac Intel hai.
4. .dmg kholo aur Blender ko Applications me drag kar do.
5. Pehli baar kholte waqt agar macOS "cannot verify" bole, to Applications me
   Blender par right-click > Open > Open dabao.

## 2. Add-on install karo

1. Blender kholo.
2. Menu **Blender > Preferences** (ya `Cmd+,`).
3. Left me **Add-ons** par click karo.
4. Us panel ke top-right me **arrow** button, phir **Install from Disk...**.
5. `blender_ai_agent-1.0.3.zip` chuno.
6. List me **AI Agent** dhoondo aur uske aage ka box tick kar do.
   Ye **3D View** category me milega.

## 3. Pehli baar chalana

1. 3D viewport me **N** dabao, sidebar khul jayega.
2. Right edge par **AI Agent** tab par click karo.
3. <https://aistudio.google.com/apikey> se key copy karke paste karo.
4. **Test key** dabao. Setup block me dikh jayega ki kaunsa model chuna aur
   kaunsa certificate store mila.
5. Apna kaam likho, jaise "make a wooden chair", aur **Send** dabao.
   Photo se banwana ho to **+ Photo** se photo lagao.

Key Blender ki preferences me rehti hai, kabhi bhi .blend file ke andar nahi.

## Dhyan rakho

- Blender 4.5 LTS mid-2027 tak supported hai; 4.5.9 abhi ka latest LTS patch hai.
- Agar koi request fail ho, message ab saaf batata hai kya galat hai (internet
  nahi, DNS, TLS, timeout, ya server ka HTTP error).
- Blender uninstall karne se uska app data bhi jaata hai, to pehle koi zaroori
  .blend project Downloads ya Drive me export kar lena.
