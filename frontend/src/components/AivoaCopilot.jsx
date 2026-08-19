import { useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { sendCopilotMessageAction } from '../store/complaintSlice';

function AivoaCopilot() {
  const dispatch = useDispatch();
  const complaintId = useSelector((state) => state.complaint.currentComplaint.id);
  const copilotMessages = useSelector((state) => state.complaint.copilotMessages);
  const copilotLoading = useSelector((state) => state.complaint.copilotLoading);
  const [input, setInput] = useState('');

  const sendMessage = () => {
    const message = input.trim();
    if (!message || copilotLoading) return;

    if (!complaintId) {
      alert('Please save the complaint first, then ask the Copilot for help.');
      return;
    }

    dispatch(sendCopilotMessageAction({ complaintId, message }));
    setInput('');
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div className="section-header">
        <h2 className="section-title">AIVOA Copilot</h2>
        <span className="badge">Active</span>
      </div>

      <div className="chat-box">
        {copilotMessages.length ? (
          copilotMessages.map((msg, index) => (
            <div key={`${msg.role}-${index}`} className={`chat-message ${msg.role}`}>
              {msg.message}
            </div>
          ))
        ) : (
          <div className="chat-message bot">I can help update complaint fields, review AI suggestions, and identify missing information.</div>
        )}
        {copilotLoading && <div className="chat-message bot">Thinking...</div>}
      </div>

      <div className="chat-input-row">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') sendMessage();
          }}
          placeholder="Try: Change the severity to Major"
          disabled={copilotLoading}
        />
        <button className="primary-btn" onClick={sendMessage} disabled={copilotLoading}>
          {copilotLoading ? '...' : 'Send'}
        </button>
      </div>
    </div>
  );
}

export default AivoaCopilot;
