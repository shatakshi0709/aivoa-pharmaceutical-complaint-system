import { configureStore } from '@reduxjs/toolkit';
import complaintReducer from './complaintSlice';

export default configureStore({
  reducer: {
    complaint: complaintReducer,
  },
});
