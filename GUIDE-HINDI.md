# AI Agent for Blender - install aur use (Hindi)

Blender ke andar ek AI agent. Tum English ya Hinglish mein likhte ho, agent scene
bana deta hai. Photo bhi laga sakte ho - agent photo dekh kar model banata hai.

App ka interface English mein hai, ye guide Hindi mein.

---

## 1. Install

### Agar single APK mila hai (Blender + agent ek saath)

1. Phone par purana Blender ho to pehle **uninstall** karo. Naya APK doosri key
   se signed hai, isliye purane ke upar install nahi hoga.
   Tumhari `.blend` files phone se delete nahi hoti - wahi rahengi, baad mein
   khul jayengi.
2. APK install karo, kholo.
3. 3D view mein **N** dabao (sidebar khulega), right side mein **AI Agent** tab
   kholo.
4. Add-on pehle se on hai. Seedha Step 2 par jao.

### Agar zip mila hai

1. Blender kholo.
2. `Edit > Preferences > Add-ons`.
3. Upar right corner ke dropdown par click karo -> **Install from Disk...**
4. `blender_ai_agent-1.0.0.zip` chuno.
5. List mein **AI Agent** dikhega - uske aage ka **checkbox tick** karo.
6. Preferences band kar do.

Agar "Add-ons" tab mein Install from Disk na dikhe, to `Get Extensions` tab ->
dropdown -> **Install from Disk...** -> wahi zip chuno. Dono jagah same zip
chalti hai.

## 2. Pehli baar: API key

1. 3D view mein **N** dabao, right side mein **AI Agent** tab kholo.
2. Panel par likha hoga **First run: enter your API key**.
3. **Where to get a key** dabao - link copy ho jayega:
   `https://aistudio.google.com/apikey`
4. Browser mein wahan jao, Google se login karo, **Create API key** dabao, key
   copy karo.
5. Blender mein wapas aao, **Key** box mein paste karo.
6. **Test key** dabao.
   - Sahi hui to: "Key works. N models found. Now pick a model."
   - Galat hui to English mein batayega: key wrong hai, limit khatam hai, ya
     internet nahi hai.
7. **Model (text and photos)** dropdown se model chuno. `gemini-2.5-flash` jaisa
   koi flash model phone par sabse tez chalta hai.
8. Bas. Chat ready hai.

Key sirf Blender ki preferences mein rehti hai - na `.blend` file mein, na kisi
file mein jo tum share karo.

## 3. Kaam kaise karta hai

1. Neeche **New request:** box mein likho, jaise:
   - `make a chair`
   - `make a pyramid of 5 cubes`
   - `build a house with a roof`
2. **Send** dabao.
3. Chat mein dikhega:
   - Tumhara message
   - Agent ka jawab
   - **Code** jo usne chalaya
4. Scene mein object ban jayega. Viewport mein dekh lo.

**Photo se banwana ho:**
1. **Attach photo** dabao - phone ka file browser khulega.
2. Photo chuno.
3. Likho `build this` ya `make it like this photo`, aur **Send** dabao.

**Popup:** chhoti sidebar phone par tang hoti hai. **Popup** button dabao - chat
alag window mein khul jayega.

**Model ya key badalni ho:** neeche **Change key / model** dabao.

## 4. Jab kuch galat ho

- **"First attempt failed. Asking the model to fix it..."** - agent ka code nahi
  chala, wo khud theek karwa raha hai. Thoda ruko.
- **"This code failed twice, so I stopped. Error: ... Try a smaller request."** -
  agent ruk gaya aur adhura object scene se hata diya. Request chhota karke
  dobara bhejo. Jaise `build a house` ki jagah `make one wall`.
- **"The free limit is used up."** - 1-2 minute ruk kar dobara bhejo.
- **"The API key is wrong or inactive."** - AI Studio se nayi key lo.
- **"No internet, or the server could not be reached."** - net check karo.

## 5. Phone par dhyan rakho

- Bade scene slow honge. Ek baar mein 1-2 object maango, phir aage badho.
- Photo bhejne se pehle add-on khud usko chhota (1024px) kar deta hai, isliye
  data kam lagta hai.
- Internet chahiye - agent ka dimaag Google ke server par hai.
- Free key ki limit hoti hai; zyada bhejne par limit khatam ka message aayega.
- OPPO A6x 5G par ye tool chalta hai par heavy scene par slow hai. Chhote kaam
  ke liye theek hai.

## 6. Add-on kya kar sakta hai / nahi

**Kar sakta hai:** primitives, modifier, material, bmesh, curve, text, light,
camera, parent/join - sab kuch jo `bpy` se hota hai.

**Nahi karta:** file save/open, internet, aur doosre Python module (`os`, `sys`,
`subprocess` band hain). Ye jaan bujh kar band hai - phone par surakshit rahe.

---

Kuch atke to bata dena, main theek kar dunga.
